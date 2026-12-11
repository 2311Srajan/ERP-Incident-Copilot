using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using IntakeService;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting.Server;
using Microsoft.AspNetCore.Hosting.Server.Features;
using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.Logging;

// Minimal test runner: each test is a named async function; any exception is a failure.
var configPath = Environment.GetEnvironmentVariable("ERP_ENGINE_CONFIG")
                 ?? Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../../../data/engine_config.json"));
var tests = new List<(string Name, Func<Task> Run)>();
void Test(string name, Func<Task> run) => tests.Add((name, run));
void Check(bool condition, string message) { if (!condition) throw new Exception(message); }

// ---------- unit tests ----------
Test("validator rejects short text and unknown source", () =>
{
    var errors = TicketValidator.Validate(new TicketRequest("hi", null, null, "fax"));
    Check(errors.Any(e => e.Field == "text"), "expected a text error");
    Check(errors.Any(e => e.Field == "source"), "expected a source error");
    Check(TicketValidator.Validate(new TicketRequest("PO stuck in approval", "ravi", "Finance", "email")).Count == 0,
          "valid ticket should pass");
    Check(TicketValidator.Validate(null).Single().Field == "body", "null body should fail");
    return Task.CompletedTask;
});

Test("redactor masks email, phone and user id with the shared config", () =>
{
    var r = Redactor.FromConfig(configPath);
    var output = r.Redact("Contact ravi.k@acme.com or call 98765 43210, user id RKUMAR01 is locked");
    Check(!output.Contains("ravi.k@acme.com"), $"email not redacted: {output}");
    Check(output.Contains("[EMAIL]") && output.Contains("[PHONE]"), $"missing tokens: {output}");
    Check(!output.Contains("98765"), $"phone not redacted: {output}");
    Check(!output.Contains("RKUMAR01"), $"user id not redacted: {output}");
    return Task.CompletedTask;
});

Test("store survives a restart and keeps the latest version of a ticket", () =>
{
    var path = Path.Combine(Path.GetTempPath(), $"intake-{Guid.NewGuid():N}.jsonl");
    var store = new TicketStore(path);
    var (t, _) = store.Add(id => NewTicket(id, TicketStatus.PendingTriage), "k1");
    store.Update(t with { Status = TicketStatus.Triaged });
    var reloaded = new TicketStore(path);
    Check(reloaded.All().Count == 1, "expected one ticket after reload");
    Check(reloaded.Get(t.Id)!.Status == TicketStatus.Triaged, "latest version should win");
    Check(reloaded.FindByIdempotencyKey("k1")?.Id == t.Id, "idempotency key should survive reload");
    var (next, _) = reloaded.Add(id => NewTicket(id, TicketStatus.PendingTriage), null);
    Check(next.Id != t.Id, "ids must not repeat after a restart");
    return Task.CompletedTask;
});

Test("redactor output matches the Python engine exactly", () =>
{
    // Expected strings were produced by engine/redact.py with the same config.
    var r = Redactor.FromConfig(configPath);
    var cases = new (string In, string Out)[]
    {
        ("Contact ravi.k@acme.com or call 98765 43210, user id RKUMAR01 is locked",
         "Contact [EMAIL] or call [PHONE], user id [USER] is locked"),
        ("Mob: +91 98765-43210, employee id emp_204 cannot login to ME21N",
         "Mob: [PHONE], employee id [USER] cannot login to ME21N"),
        ("PO 4500012345 stuck, ping 9876543210 asap", "PO 4500012345 stuck, ping [PHONE] asap"),
    };
    foreach (var (input, expected) in cases)
        Check(r.Redact(input) == expected, $"got '{r.Redact(input)}', expected '{expected}'");
    return Task.CompletedTask;
});

// ---------- API tests (real HTTP on a random local port) ----------
Test("POST /api/tickets triages, redacts and returns 201", async () =>
{
    var fake = new FakeTriage();
    await using var api = await StartApi(fake);
    var response = await api.Client.PostAsJsonAsync("/api/tickets",
        new { text = "PO 4500012345 stuck in approval, mail me at a.b@x.com", reportedBy = "Ravi", source = "email" });
    Check(response.StatusCode == HttpStatusCode.Created, $"expected 201, got {(int)response.StatusCode}");
    var body = await response.Content.ReadFromJsonAsync<JsonElement>();
    Check(body.GetProperty("status").GetString() == "triaged", "status should be triaged");
    Check(body.GetProperty("triage").GetProperty("module").GetString() == "MM", "module should come from triage");
    Check(!fake.Received.Single().Contains("a.b@x.com"), "triage API must only see redacted text");
    Check(response.Headers.Location!.ToString().StartsWith("/api/tickets/INT-"), "Location header");
});

Test("invalid ticket returns 400 with field errors", async () =>
{
    await using var api = await StartApi(new FakeTriage());
    var response = await api.Client.PostAsJsonAsync("/api/tickets", new { text = "x" });
    Check(response.StatusCode == HttpStatusCode.BadRequest, $"expected 400, got {(int)response.StatusCode}");
    var body = await response.Content.ReadFromJsonAsync<JsonElement>();
    Check(body.GetProperty("errors")[0].GetProperty("field").GetString() == "text", "field error expected");
});

Test("same Idempotency-Key does not create a duplicate", async () =>
{
    var fake = new FakeTriage();
    await using var api = await StartApi(fake);
    for (var i = 0; i < 3; i++)
    {
        using var req = new HttpRequestMessage(HttpMethod.Post, "/api/tickets")
            { Content = JsonContent.Create(new { text = "IDoc status 51 in WE02" }) };
        req.Headers.Add("Idempotency-Key", "mail-123");
        var r = await api.Client.SendAsync(req);
        Check(r.StatusCode == (i == 0 ? HttpStatusCode.Created : HttpStatusCode.OK), $"call {i}: {(int)r.StatusCode}");
    }
    var all = await api.Client.GetFromJsonAsync<JsonElement>("/api/tickets");
    Check(all.GetArrayLength() == 1, "expected exactly one ticket");
    Check(fake.Received.Count == 1, "triage should run once");
});

Test("triage outage saves ticket as pending, retry completes it", async () =>
{
    var fake = new FakeTriage { Down = true };
    await using var api = await StartApi(fake);
    var created = await (await api.Client.PostAsJsonAsync("/api/tickets", new { text = "user locked SU01" }))
        .Content.ReadFromJsonAsync<JsonElement>();
    Check(created.GetProperty("status").GetString() == "pending_triage", "should be pending while down");
    var id = created.GetProperty("id").GetString();
    var stillDown = await api.Client.PostAsync($"/api/tickets/{id}/retry-triage", null);
    Check(stillDown.StatusCode == HttpStatusCode.ServiceUnavailable, "retry should 503 while down");
    fake.Down = false;
    var retried = await (await api.Client.PostAsync($"/api/tickets/{id}/retry-triage", null))
        .Content.ReadFromJsonAsync<JsonElement>();
    Check(retried.GetProperty("status").GetString() == "triaged", "retry should triage");
    var pending = await api.Client.GetFromJsonAsync<JsonElement>("/api/tickets?status=pending_triage");
    Check(pending.GetArrayLength() == 0, "nothing should be pending after retry");
});

Test("stats count tickets by status, module and priority", async () =>
{
    await using var api = await StartApi(new FakeTriage());
    foreach (var text in new[] { "PO stuck", "IDoc 51 error", "invoice block MIRO" })
        await api.Client.PostAsJsonAsync("/api/tickets", new { text });
    var stats = await api.Client.GetFromJsonAsync<JsonElement>("/api/stats");
    Check(stats.GetProperty("total").GetInt32() == 3, "total");
    Check(stats.GetProperty("byModule").GetProperty("MM").GetInt32() == 3, "byModule");
    Check(stats.GetProperty("byStatus").GetProperty("triaged").GetInt32() == 3, "byStatus");
    Check(stats.GetProperty("byPriority").GetProperty("P3").GetInt32() == 3, "byPriority");
});

Test("HttpTriageClient talks to a real HTTP triage endpoint", async () =>
{
    // A stand-in for the Python FastAPI service, returning its JSON shape.
    var fakeBuilder = WebApplication.CreateBuilder();
    fakeBuilder.WebHost.UseUrls("http://127.0.0.1:0");
    fakeBuilder.Logging.ClearProviders();
    var fakePy = fakeBuilder.Build();
    fakePy.MapPost("/api/triage", () => Results.Json(new
    {
        module = "FI", priority = "P2", runbook_id = "RB-FI-01", confidence = 0.81,
        needs_review = false, out_of_scope = false, similar = Array.Empty<object>(),
    }));
    await fakePy.StartAsync();
    var url = fakePy.Services.GetRequiredService<IServer>().Features.Get<IServerAddressesFeature>()!.Addresses.First();
    try
    {
        await using var api = await StartApi(null, url);
        var body = await (await api.Client.PostAsJsonAsync("/api/tickets", new { text = "F110 payment run failed" }))
            .Content.ReadFromJsonAsync<JsonElement>();
        var triage = body.GetProperty("triage");
        Check(triage.GetProperty("runbookId").GetString() == "RB-FI-01", "runbook id mapped from snake_case");
        Check(Math.Abs(triage.GetProperty("confidence").GetDouble() - 0.81) < 1e-9, "confidence");
    }
    finally { await fakePy.StopAsync(); }
});

// ---------- run ----------
var failed = 0;
foreach (var (name, run) in tests)
{
    try { await run(); Console.WriteLine($"PASS  {name}"); }
    catch (Exception e) { failed++; Console.WriteLine($"FAIL  {name}\n      {e.Message}"); }
}
Console.WriteLine($"\n{tests.Count - failed}/{tests.Count} tests passed");
return failed == 0 ? 0 : 1;

Ticket NewTicket(string id, TicketStatus status) =>
    new(id, "text", null, null, "portal", DateTimeOffset.UtcNow, status, null, null);

async Task<RunningApi> StartApi(ITriageClient? triage, string? triageUrl = null)
{
    var store = Path.Combine(Path.GetTempPath(), $"intake-{Guid.NewGuid():N}.jsonl");
    var app = IntakeApp.Build(["--urls", "http://127.0.0.1:0", "--Logging:LogLevel:Default=Warning"], o =>
    {
        o.StorePath = store;
        o.ConfigPath = configPath;
        if (triageUrl is not null) o.TriageUrl = triageUrl;
    }, triage);
    await app.StartAsync();
    var address = app.Services.GetRequiredService<IServer>().Features.Get<IServerAddressesFeature>()!.Addresses.First();
    return new RunningApi(app, new HttpClient { BaseAddress = new Uri(address) });
}

sealed record RunningApi(WebApplication App, HttpClient Client) : IAsyncDisposable
{
    public async ValueTask DisposeAsync() { Client.Dispose(); await App.StopAsync(); await App.DisposeAsync(); }
}

sealed class FakeTriage : ITriageClient
{
    public bool Down { get; set; }
    public List<string> Received { get; } = [];
    public Task<TriageResult?> TriageAsync(string text, CancellationToken ct)
    {
        if (Down) return Task.FromResult<TriageResult?>(null);
        Received.Add(text);
        return Task.FromResult<TriageResult?>(new TriageResult("MM", "P3", "RB-MM-01", 0.72, false, false));
    }
}
