using System.Net.Http.Json;

namespace IntakeService;

public interface ITriageClient
{
    /// <summary>Returns the triage result, or null if the triage API could not be reached.</summary>
    Task<TriageResult?> TriageAsync(string text, CancellationToken ct);
}

/// <summary>Calls the Python FastAPI service: POST /api/triage.</summary>
public sealed class HttpTriageClient(HttpClient http, ILogger<HttpTriageClient> log) : ITriageClient
{
    public async Task<TriageResult?> TriageAsync(string text, CancellationToken ct)
    {
        try
        {
            using var response = await http.PostAsJsonAsync("/api/triage", new { text, use_llm = false }, ct);
            if (!response.IsSuccessStatusCode)
            {
                log.LogWarning("Triage API returned {Status}", (int)response.StatusCode);
                return null;
            }
            return (await response.Content.ReadFromJsonAsync<PyTriageResponse>(cancellationToken: ct))?.ToResult();
        }
        catch (Exception e) when (e is HttpRequestException or TaskCanceledException or System.Text.Json.JsonException)
        {
            // The ticket is still saved as pending_triage and can be retried later.
            log.LogWarning("Triage API unavailable: {Message}", e.Message);
            return null;
        }
    }
}
