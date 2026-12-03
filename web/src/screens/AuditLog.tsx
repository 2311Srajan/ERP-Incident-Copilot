import type { Decision } from "../store";

export function AuditLog({ decisions, onReset }: { decisions: Decision[]; onReset: () => void }) {
  if (!decisions.length) {
    return <p className="page">No decisions yet. Approve, edit or escalate a ticket and it will be logged here.</p>;
  }
  return (
    <div className="page">
      <p className="muted">Ticket text is redacted before it is saved in this browser.</p>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Time</th>
              <th>Ticket</th>
              <th>Decision</th>
              <th>Runbook</th>
              <th>Priority</th>
              <th className="num">Confidence</th>
            </tr>
          </thead>
          <tbody>
            {decisions.map((d) => (
              <tr key={d.ticketId + d.time}>
                <td className="nowrap">{new Date(d.time).toLocaleString()}</td>
                <td>
                  {d.text} <span className="muted">{d.ticketId}</span>
                </td>
                <td>
                  {d.action}
                  {d.team && ` to ${d.team}`}
                </td>
                <td>{d.label}</td>
                <td>{d.priority}</td>
                <td className="num">{Math.round(d.confidence * 100)}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button onClick={onReset}>Clear saved data</button>
    </div>
  );
}
