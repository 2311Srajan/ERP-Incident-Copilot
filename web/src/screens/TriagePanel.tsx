import { useState } from "react";
import { type Engine, OOS } from "../engine/triage";
import type { Triage } from "../engine/types";
import { draftWithGemini } from "../gemini";
import type { Action, Decision } from "../store";
import type { InboxTicket } from "./Inbox";

// Kept in memory only: never written to storage.
let geminiKey = "";

interface Props {
  engine: Engine;
  ticket: InboxTicket;
  result: Triage;
  decision: Decision | undefined;
  onDecide: (action: Action, label: string | null) => void;
}

const percent = (n: number) => `${Math.round(n * 100)}%`;

export function TriagePanel({ engine, ticket, result, decision, onDecide }: Props) {
  const suggested = result.outOfScope ? OOS : (result.runbook?.id ?? null);
  const [label, setLabel] = useState(suggested);
  const [reply, setReply] = useState(result.draftReply);
  const [editing, setEditing] = useState(false);
  const runbook = engine.runbooks.get(label ?? "");

  function changeLabel(next: string) {
    setLabel(next || null);
    setReply(engine.replyFor(next || null));
  }

  return (
    <section className="triage">
      <p className="ticket-text">{ticket.text}</p>

      <dl className="facts">
        <div>
          <dt>Module</dt>
          <dd>{result.module}</dd>
        </div>
        <div>
          <dt>Priority</dt>
          <dd>
            {result.priority} <small>{result.priorityReason}</small>
          </dd>
        </div>
        <div>
          <dt>Confidence</dt>
          <dd>
            {percent(result.confidence)}
            <div className="meter" title={`Review threshold ${percent(engine.config.threshold)}`}>
              <i style={{ width: percent(result.confidence) }} />
              <b style={{ left: percent(engine.config.threshold) }} />
            </div>
          </dd>
        </div>
      </dl>

      {result.needsReview && !decision && (
        <p className="review">
          <strong>⚠ Needs human review.</strong> Confidence is below {percent(engine.config.threshold)}, so one-click
          approval is off. Check the runbook, then edit and approve, or escalate.
        </p>
      )}

      <div className="columns">
        <div>
          <h2>{runbook ? runbook.title : label === OOS ? "Not an SAP ticket" : "No matching runbook"}</h2>
          {runbook ? (
            <>
              <p className="muted">
                {runbook.id}. {runbook.root_cause}
              </p>
              <ol>
                {runbook.steps.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ol>
              <p className="codes">
                {runbook.tcodes.map((c) => (
                  <code key={c}>{c}</code>
                ))}
              </p>
            </>
          ) : (
            <p>
              {label === OOS
                ? "Route this to the IT service desk, HR or Facilities. No SAP runbook applies."
                : "Choose a runbook with Edit, or escalate to L2."}
            </p>
          )}
          {!result.outOfScope && (
            <>
              <h2>Similar past incidents</h2>
              <ul className="similar">
                {result.similar.map((s) => (
                  <li key={s.id}>
                    {s.text}
                    <span className="muted">
                      {s.id}, {percent(s.similarity)} similar. Resolved with{" "}
                      {engine.runbooks.get(s.runbook)?.title ?? "another team"}.
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>

        <div>
          <h2>Reply to user</h2>
          {editing && (
            <label>
              Runbook
              <select value={label ?? ""} onChange={(e) => changeLabel(e.target.value)}>
                <option value="">Choose a runbook</option>
                <option value={OOS}>Out of scope (not SAP)</option>
                {[...engine.runbooks.values()].map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.module}: {r.title}
                  </option>
                ))}
              </select>
            </label>
          )}
          <textarea
            aria-label="Reply to user"
            rows={11}
            readOnly={!editing}
            value={reply}
            onChange={(e) => setReply(e.target.value)}
          />
          {decision ? (
            <p className="decided">
              {decision.action === "escalated"
                ? `Escalated to ${decision.team}.`
                : `${decision.action === "edited" ? "Edited and approved" : "Approved"} as "${decision.label}". The copilot learned from this ticket.`}
            </p>
          ) : (
            <div className="actions">
              {editing ? (
                <button className="primary" disabled={!label} onClick={() => onDecide("edited", label)}>
                  Approve edited version
                </button>
              ) : (
                <>
                  <button className="primary" disabled={result.needsReview} onClick={() => onDecide("approved", label)}>
                    {result.outOfScope ? "Approve routing" : "Approve"}
                  </button>
                  <button onClick={() => setEditing(true)}>Edit</button>
                </>
              )}
              <button onClick={() => onDecide("escalated", label)}>Escalate to L2</button>
            </div>
          )}
          {runbook && !decision && (
            <GeminiDraft
              redacted={engine.redact(ticket.text)}
              draft={async (key) => {
                setReply(await draftWithGemini(key, engine.redact(ticket.text), runbook));
                setEditing(true);
              }}
            />
          )}
        </div>
      </div>
    </section>
  );
}

function GeminiDraft({ redacted, draft }: { redacted: string; draft: (key: string) => Promise<void> }) {
  const [key, setKey] = useState(geminiKey);
  const [status, setStatus] = useState("");

  async function run() {
    geminiKey = key;
    setStatus("Drafting…");
    try {
      await draft(key);
      setStatus("Draft ready. Check it before you approve.");
    } catch (error) {
      setStatus(`${error instanceof Error ? error.message : "Request failed"}. The standard reply still works.`);
    }
  }

  return (
    <details>
      <summary>Draft with Gemini (optional)</summary>
      <label>
        Gemini API key
        <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} />
      </label>
      <p className="muted">The key stays in this tab. Only the runbook and this redacted text are sent:</p>
      <blockquote>{redacted}</blockquote>
      <button disabled={!key || status === "Drafting…"} onClick={run}>
        Draft reply
      </button>
      <p role="status">{status}</p>
    </details>
  );
}
