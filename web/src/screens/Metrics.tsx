import results from "../../../reports/eval_results.json";
import type { State } from "../store";

const percent = (n: number) => `${Math.round(n * 100)}%`;

const EVAL_ROWS = [
  ["Correct runbook", results.runbook_top1_accuracy],
  ["Correct module", results.module_accuracy],
  ["Correct priority", results.priority_accuracy],
  ["Out-of-scope precision", results.out_of_scope_precision],
  ["Out-of-scope recall", results.out_of_scope_recall],
  ["Accuracy above threshold", results.accuracy_above_threshold],
  ["Tickets above threshold", results.coverage_above_threshold],
] as const;

export function Metrics({ state }: { state: State }) {
  const triaged = Object.values(state.triaged);
  const count = (action: string) => state.decisions.filter((d) => d.action === action).length;
  const latency = triaged.length ? triaged.reduce((sum, t) => sum + t.ms, 0) / triaged.length : 0;
  const modules = new Map<string, number>();
  triaged.forEach((t) => modules.set(t.module, (modules.get(t.module) ?? 0) + 1));
  const ranked = [...modules].sort((a, b) => b[1] - a[1]);

  const tiles: [string, string | number][] = [
    ["Triaged", triaged.length],
    ["Approved in one click", count("approved")],
    ["Edited", count("edited")],
    ["Escalated", count("escalated")],
    ["P1 tickets", triaged.filter((t) => t.priority === "P1").length],
    ["Average triage time", `${latency.toFixed(1)} ms`],
  ];

  return (
    <div className="page">
      <h2>This browser</h2>
      <dl className="tiles">
        {tiles.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>

      <h2>Triaged tickets by module</h2>
      <div className="bars">
        {ranked.map(([name, n]) => (
          <div key={name} title={`${name}: ${n} of ${triaged.length} tickets`}>
            <span>{name}</span>
            <span className="bar">
              <i style={{ width: `${(n / ranked[0][1]) * 100}%` }} />
              {n}
            </span>
          </div>
        ))}
        {!ranked.length && <p className="muted">Open a ticket in the inbox to see it here.</p>}
      </div>

      <h2>Held-out evaluation</h2>
      <p className="measure">
        {results.tickets} synthetic tickets in different wording from the training data, run once after the engine was
        frozen. The sample is small, so read each result with its range. Below the {percent(results.confidence_threshold)}{" "}
        confidence threshold, a person must review the ticket.
      </p>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Measure</th>
              <th className="num">Result</th>
              <th className="num">Tickets</th>
              <th className="num">95% range</th>
            </tr>
          </thead>
          <tbody>
            {EVAL_ROWS.map(([name, m]) => (
              <tr key={name}>
                <td>{name}</td>
                <td className="num">{percent(m.value)}</td>
                <td className="num">
                  {m.hits} of {m.n}
                </td>
                <td className="num">
                  {percent(m.ci95[0])} to {percent(m.ci95[1])}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
