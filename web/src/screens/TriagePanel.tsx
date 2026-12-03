import { useState } from "react";
import { type AgentAnswer, gemini, merge, runAgent } from "../engine/agent";
import { type Engine, OOS } from "../engine/triage";
import type { Triage } from "../engine/types";
import type { Action, Decision } from "../store";
import type { InboxTicket } from "./Inbox";

// Kept in memory only: never written to storage.
let geminiKey = "";

interface Props {
  engine: Engine;
  ticket: InboxTicket;
  result: Triage;
  decision: Decision | undefined;
  onDecide: (action: Action, label: string | null, result: Triage) => void;
}

const percent = (n: number) => `${Math.round(n * 100)}%`;

export function TriagePanel({ engine, ticket, result: base, decision, onDecide }: Props) {
  const [answer, setAnswer] = useState<AgentAnswer | null>(null);
  const [busy, setBusy] = useState(false);
  const result = answer ? merge(engine, base, answer) : base;
  const [label, setLabel] = useState(base.outOfScope ? OOS : (base.runbook?.id ?? null));
  const [reply, setReply] = useState(base.draftReply);
  const [editing, setEditing] = useState(false);
  const runbook = engine.runbooks.get(label ?? "");

  function changeLabel(next: string) {
    setLabel(next || null);
    setReply(engine.replyFor(next || null));
  }

  async function askAgent(key: string) {
    setBusy(true);
    try {
      const next = await runAgent(engine, ticket.text, gemini(key));
      if (!next) throw new Error("The agent did not reach an answer");
      setAnswer(next);
      setLabel(next.label);
      setReply(next.reply);
    } finally {
      setBusy(false);
    }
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
          <strong>⚠ Needs human review.</strong>{" "}
          {base.needsReview
            ? `Confidence is below ${percent(engine.config.threshold)}`
            : "The agent and the search engine disagree"}
          , so one-click approval is off. Check the runbook, then edit and approve, or escalate.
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
                <button className="primary" disabled={!label || busy} onClick={() => onDecide("edited", label, result)}>
                  Approve edited version
                </button>
              ) : (
                <>
                  <button
                    className="primary"
                    disabled={result.needsReview || busy}
                    onClick={() => onDecide("approved", label, result)}
                  >
                    {result.outOfScope ? "Approve routing" : "Approve"}
                  </button>
                  <button onClick={() => setEditing(true)}>Edit</button>
                </>
              )}
              <button disabled={busy} onClick={() => onDecide("escalated", label, result)}>
                Escalate to L2
              </button>
            </div>
          )}
          {!decision && <AgentPanel redacted={engine.redact(ticket.text)} answer={answer} busy={busy} ask={askAgent} />}
        </div>
      </div>
    </section>
  );
}

interface AgentProps {
  redacted: string;
  answer: AgentAnswer | null;
  busy: boolean;
  ask: (key: string) => Promise<void>;
}

function AgentPanel({ redacted, answer, busy, ask }: AgentProps) {
  const [key, setKey] = useState(geminiKey);
  const [error, setError] = useState("");

  async function run() {
    geminiKey = key;
    setError("");
    try {
      await ask(key);
    } catch (e) {
      setError(`${e instanceof Error ? e.message : "Request failed"}. The search result still stands.`);
    }
  }

  return (
    <details>
      <summary>Ask the AI agent (optional)</summary>
      <p className="muted">
        Experimental: its accuracy has not been measured yet. The agent searches past incidents, reads a runbook and
        suggests a triage. It needs your own Gemini API key, which
        stays in this tab. Gemini receives the runbooks, similar past tickets and this redacted text:
      </p>
      <blockquote>{redacted}</blockquote>
      <label>
        Gemini API key
        <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} />
      </label>
      <button disabled={!key || busy} onClick={run}>
        {busy ? "Agent is working…" : "Run agent"}
      </button>
      <div role="status">
        {error && <p>{error}</p>}
        {answer && (
          <>
            <ol className="trace">
              {answer.steps.map((s, i) => (
                <li key={i}>{s}</li>
              ))}
              <li>Submitted for approval</li>
            </ol>
            <p>{answer.reason}</p>
          </>
        )}
      </div>
    </details>
  );
}
