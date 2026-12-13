using System.Text.Json.Serialization;

namespace IntakeService;

public enum TicketStatus { Triaged, PendingTriage }

public sealed record TicketRequest(string? Text, string? ReportedBy, string? Department, string? Source);

/// <summary>The subset of the triage result that the intake service keeps.</summary>
public sealed record TriageResult(string? Module, string? Priority, string? RunbookId, double Confidence,
                                  bool NeedsReview, bool OutOfScope);

/// <summary>Wire format of the Python FastAPI response (snake_case).</summary>
internal sealed record PyTriageResponse(
    [property: JsonPropertyName("module")] string? Module,
    [property: JsonPropertyName("priority")] string? Priority,
    [property: JsonPropertyName("runbook_id")] string? RunbookId,
    [property: JsonPropertyName("confidence")] double Confidence,
    [property: JsonPropertyName("needs_review")] bool NeedsReview,
    [property: JsonPropertyName("out_of_scope")] bool OutOfScope)
{
    public TriageResult ToResult() => new(Module, Priority, RunbookId, Confidence, NeedsReview, OutOfScope);
}

public sealed record Ticket(
    string Id,
    string Text,
    string? ReportedBy,
    string? Department,
    string Source,
    DateTimeOffset ReceivedAt,
    TicketStatus Status,
    TriageResult? Triage,
    string? IdempotencyKey);

public sealed record ValidationError(string Field, string Message);
