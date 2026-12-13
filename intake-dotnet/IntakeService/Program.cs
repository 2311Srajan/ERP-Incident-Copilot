using IntakeService;

var app = IntakeApp.Build(args);
app.Run();

namespace IntakeService
{
    public sealed class IntakeOptions
    {
        public string TriageUrl { get; set; } = "http://localhost:8000";
        public string StorePath { get; set; } = "var/intake/tickets.jsonl";
        public string ConfigPath { get; set; } = "../data/engine_config.json";
        public int TriageTimeoutSeconds { get; set; } = 5;
    }

    public static class IntakeApp
    {
        public static WebApplication Build(string[] args, Action<IntakeOptions>? configure = null,
                                           ITriageClient? triageClient = null)
        {
            var builder = WebApplication.CreateBuilder(args);
            var options = builder.Configuration.GetSection("Intake").Get<IntakeOptions>() ?? new IntakeOptions();
            configure?.Invoke(options);

            builder.Services.AddSingleton(options);
            builder.Services.AddSingleton(new TicketStore(options.StorePath));
            builder.Services.AddSingleton(Redactor.FromConfig(options.ConfigPath));
            builder.Services.ConfigureHttpJsonOptions(o =>
            {
                foreach (var c in TicketStore.Json.Converters) o.SerializerOptions.Converters.Add(c);
            });
            if (triageClient is not null)
                builder.Services.AddSingleton(triageClient);
            else
                builder.Services.AddHttpClient<ITriageClient, HttpTriageClient>(c =>
                {
                    c.BaseAddress = new Uri(options.TriageUrl);
                    c.Timeout = TimeSpan.FromSeconds(options.TriageTimeoutSeconds);
                });

            var app = builder.Build();
            MapEndpoints(app);
            return app;
        }

        private static void MapEndpoints(WebApplication app)
        {
            app.MapGet("/health", () => Results.Ok(new { status = "ok" }));

            app.MapPost("/api/tickets", async (TicketRequest? request, HttpContext http, TicketStore store,
                                                Redactor redactor, ITriageClient triage, CancellationToken ct) =>
            {
                var errors = TicketValidator.Validate(request);
                if (errors.Count > 0) return Results.BadRequest(new { errors });

                var key = http.Request.Headers["Idempotency-Key"].FirstOrDefault();
                if (key is not null && store.FindByIdempotencyKey(key) is { } seen)
                    return Results.Ok(seen);

                // Redact before the text is stored or sent anywhere.
                var text = redactor.Redact(request!.Text!.Trim());
                var result = await triage.TriageAsync(text, ct);

                var (ticket, created) = store.Add(id => new Ticket(
                    id, text, request.ReportedBy?.Trim(), request.Department?.Trim(),
                    request.Source?.ToLowerInvariant() ?? "portal", DateTimeOffset.UtcNow,
                    result is null ? TicketStatus.PendingTriage : TicketStatus.Triaged, result, key), key);
                return created ? Results.Created($"/api/tickets/{ticket.Id}", ticket) : Results.Ok(ticket);
            });

            app.MapGet("/api/tickets/{id}", (string id, TicketStore store) =>
                store.Get(id) is { } t ? Results.Ok(t) : Results.NotFound());

            app.MapGet("/api/tickets", (string? status, string? module, TicketStore store) =>
            {
                IEnumerable<Ticket> tickets = store.All();
                if (status is not null)
                    tickets = tickets.Where(t => string.Equals(StatusName(t.Status), status, StringComparison.OrdinalIgnoreCase));
                if (module is not null)
                    tickets = tickets.Where(t => string.Equals(t.Triage?.Module, module, StringComparison.OrdinalIgnoreCase));
                return Results.Ok(tickets.ToList());
            });

            // Re-run triage for tickets saved while the triage API was down.
            app.MapPost("/api/tickets/{id}/retry-triage", async (string id, TicketStore store, ITriageClient triage,
                                                                 CancellationToken ct) =>
            {
                if (store.Get(id) is not { } ticket) return Results.NotFound();
                if (ticket.Status == TicketStatus.Triaged) return Results.Ok(ticket);
                var result = await triage.TriageAsync(ticket.Text, ct);
                if (result is null) return Results.Problem("Triage API is still unavailable.", statusCode: 503);
                return Results.Ok(store.Update(ticket with { Status = TicketStatus.Triaged, Triage = result }));
            });

            app.MapGet("/api/stats", (TicketStore store) =>
            {
                var all = store.All();
                var triaged = all.Where(t => t.Triage is not null).ToList();
                return Results.Ok(new
                {
                    total = all.Count,
                    byStatus = all.GroupBy(t => StatusName(t.Status)).ToDictionary(g => g.Key, g => g.Count()),
                    byModule = triaged.GroupBy(t => t.Triage!.Module ?? "unknown").ToDictionary(g => g.Key, g => g.Count()),
                    byPriority = triaged.GroupBy(t => t.Triage!.Priority ?? "unknown").ToDictionary(g => g.Key, g => g.Count()),
                    needsReview = triaged.Count(t => t.Triage!.NeedsReview),
                });
            });
        }

        private static string StatusName(TicketStatus s) => s == TicketStatus.Triaged ? "triaged" : "pending_triage";
    }
}
