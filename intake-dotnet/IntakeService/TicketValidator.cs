namespace IntakeService;

public static class TicketValidator
{
    public static readonly string[] Sources = ["portal", "email", "phone", "document"];

    public static List<ValidationError> Validate(TicketRequest? request)
    {
        var errors = new List<ValidationError>();
        if (request is null)
        {
            errors.Add(new("body", "A JSON body is required."));
            return errors;
        }
        var text = request.Text?.Trim() ?? "";
        if (text.Length < 3) errors.Add(new("text", "Text must be at least 3 characters."));
        if (text.Length > 5000) errors.Add(new("text", "Text must be at most 5000 characters."));
        if (request.ReportedBy is { Length: > 100 }) errors.Add(new("reportedBy", "Must be at most 100 characters."));
        if (request.Department is { Length: > 100 }) errors.Add(new("department", "Must be at most 100 characters."));
        if (request.Source is not null && !Sources.Contains(request.Source.ToLowerInvariant()))
            errors.Add(new("source", $"Must be one of: {string.Join(", ", Sources)}."));
        return errors;
    }
}
