using System.Text.Json;
using System.Text.Json.Serialization;

namespace IntakeService;

/// <summary>
/// Append-only JSON Lines store. Every change is a new line; the latest line for an id wins.
/// Writes are serialised with a lock so concurrent requests cannot interleave lines.
/// </summary>
public sealed class TicketStore
{
    public static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web)
    {
        Converters = { new JsonStringEnumConverter(JsonNamingPolicy.SnakeCaseLower) },
    };

    private readonly string _path;
    private readonly object _lock = new();
    private readonly Dictionary<string, Ticket> _byId = new();
    private readonly Dictionary<string, string> _byKey = new();
    private int _sequence;

    public TicketStore(string path)
    {
        _path = path;
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(path))!);
        if (!File.Exists(path)) return;
        foreach (var line in File.ReadLines(path))
        {
            if (string.IsNullOrWhiteSpace(line)) continue;
            Index(JsonSerializer.Deserialize<Ticket>(line, Json)!);
        }
        _sequence = _byId.Count;
    }

    public Ticket? Get(string id) { lock (_lock) return _byId.GetValueOrDefault(id); }

    public Ticket? FindByIdempotencyKey(string key)
    {
        lock (_lock) return _byKey.TryGetValue(key, out var id) ? _byId[id] : null;
    }

    public IReadOnlyList<Ticket> All() { lock (_lock) return _byId.Values.OrderBy(t => t.ReceivedAt).ToList(); }

    /// <summary>Adds a ticket, or returns the existing one if the idempotency key was seen before.</summary>
    public (Ticket Ticket, bool Created) Add(Func<string, Ticket> create, string? idempotencyKey)
    {
        lock (_lock)
        {
            if (idempotencyKey is not null && _byKey.TryGetValue(idempotencyKey, out var existing))
                return (_byId[existing], false);
            var ticket = create($"INT-{++_sequence:D5}") with { IdempotencyKey = idempotencyKey };
            Append(ticket);
            return (ticket, true);
        }
    }

    public Ticket Update(Ticket ticket) { lock (_lock) { Append(ticket); return ticket; } }

    private void Append(Ticket ticket)
    {
        File.AppendAllText(_path, JsonSerializer.Serialize(ticket, Json) + "\n");
        Index(ticket);
    }

    private void Index(Ticket ticket)
    {
        _byId[ticket.Id] = ticket;
        if (ticket.IdempotencyKey is not null) _byKey[ticket.IdempotencyKey] = ticket.Id;
    }
}
