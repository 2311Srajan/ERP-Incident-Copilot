using System.Text.Json;
using System.Text.RegularExpressions;

namespace IntakeService;

/// <summary>
/// Applies the same PII redaction rules as the Python and TypeScript engines,
/// read from data/engine_config.json, so all three stay in step.
/// </summary>
public sealed class Redactor
{
    private readonly List<(Regex Pattern, string Replace)> _rules = [];

    public Redactor(IEnumerable<(string Pattern, bool IgnoreCase, string Replace)> rules)
    {
        foreach (var (pattern, ignoreCase, replace) in rules)
        {
            var options = RegexOptions.CultureInvariant | (ignoreCase ? RegexOptions.IgnoreCase : 0);
            // Python's \d and \b are ASCII-only under re.ASCII; mirror that in .NET.
            var ascii = pattern.Replace(@"\d", "[0-9]");
            _rules.Add((new Regex(ascii, options, TimeSpan.FromSeconds(1)), replace));
        }
    }

    public static Redactor FromConfig(string configPath)
    {
        using var doc = JsonDocument.Parse(File.ReadAllText(configPath));
        var rules = doc.RootElement.GetProperty("redaction").EnumerateArray()
            .Select(r => (r.GetProperty("pattern").GetString()!,
                          r.GetProperty("ignore_case").GetBoolean(),
                          r.GetProperty("replace").GetString()!));
        return new Redactor(rules);
    }

    public string Redact(string text)
    {
        foreach (var (pattern, replace) in _rules)
            text = pattern.Replace(text, replace);
        return text;
    }
}
