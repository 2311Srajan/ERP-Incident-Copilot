import { useState } from "react";
import type { Runbook } from "../engine/types";

export function Runbooks({ runbooks }: { runbooks: Runbook[] }) {
  const [query, setQuery] = useState("");
  const shown = runbooks.filter((r) => JSON.stringify(r).toLowerCase().includes(query.trim().toLowerCase()));
  return (
    <div className="page">
      <label>
        Search {runbooks.length} synthetic runbooks
        <input type="search" placeholder="Module, T-code or symptom" value={query} onChange={(e) => setQuery(e.target.value)} />
      </label>
      {shown.map((r) => (
        <details key={r.id} className="runbook">
          <summary>
            <span className="muted">{r.module}</span> {r.title}
          </summary>
          <p>{r.root_cause}</p>
          <ol>
            {r.steps.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ol>
          <p className="codes">
            {r.tcodes.map((c) => (
              <code key={c}>{c}</code>
            ))}
          </p>
          <p className="muted">
            {r.id}. Default priority {r.default_priority}. Escalates to {r.escalation_team}.
          </p>
        </details>
      ))}
      {!shown.length && <p>No runbook matches "{query}".</p>}
    </div>
  );
}
