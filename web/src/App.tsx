import { useEffect, useState } from "react";
import configJson from "../../data/engine_config.json";
import samples from "../../data/inbox_samples.json";
import runbooksJson from "../../data/runbooks.json";
import trainJson from "../../data/tickets_train.json";
import { Engine } from "./engine/triage";
import type { Triage } from "./engine/types";
import { AuditLog } from "./screens/AuditLog";
import { type InboxTicket, Inbox } from "./screens/Inbox";
import { Metrics } from "./screens/Metrics";
import { Runbooks } from "./screens/Runbooks";
import { type Action, emptyState, loadState, saveState, type State } from "./store";

const TABS = ["Inbox", "Metrics", "Runbooks", "Audit log"] as const;

const buildEngine = (state: State) => new Engine(runbooksJson, [...trainJson, ...state.learned], configJson);

export function App() {
  const [tab, setTab] = useState<(typeof TABS)[number]>("Inbox");
  const [state, setState] = useState(loadState);
  const [engine, setEngine] = useState(() => buildEngine(state));
  // Pasted tickets stay in memory only, because they may hold personal data.
  const [tickets, setTickets] = useState<InboxTicket[]>(samples);
  const [selectedId, setSelectedId] = useState(samples[0].id);

  useEffect(() => saveState(state), [state]);

  function addTicket(text: string) {
    const id = `T-${Date.now().toString(36).slice(-5).toUpperCase()}`;
    setTickets([{ id, from: "Pasted", text }, ...tickets]);
    setSelectedId(id);
  }

  function recordTriage(id: string, result: Triage, ms: number) {
    const record = { module: result.module, priority: result.priority, ms };
    setState((s) => (s.triaged[id] ? s : { ...s, triaged: { ...s.triaged, [id]: record } }));
  }

  function decide(ticket: InboxTicket, result: Triage, action: Action, label: string | null) {
    const runbook = engine.runbooks.get(label ?? "");
    // A low-confidence guess must not choose the team: send it to general L2.
    const team = result.needsReview ? undefined : runbook?.escalation_team;
    const learned =
      action !== "escalated" && label ? [engine.learn(ticket.id, ticket.text, label, result.priority)] : [];
    setState((s) => ({
      ...s,
      learned: [...s.learned, ...learned],
      decisions: [
        {
          ticketId: ticket.id,
          time: new Date().toISOString(),
          action,
          text: engine.redact(ticket.text),
          label: runbook?.title ?? (label ? "Out of scope" : "Unclassified"),
          priority: result.priority,
          confidence: result.confidence,
          team: action === "escalated" ? (team ?? "AMS L2") : null,
        },
        ...s.decisions,
      ],
    }));
  }

  function reset() {
    if (!window.confirm("Clear all decisions, metrics and learned tickets in this browser?")) return;
    setState(emptyState);
    setEngine(buildEngine(emptyState));
  }

  return (
    <>
      <header className="topbar">
        <h1>ERP Incident Copilot</h1>
        <nav>
          {TABS.map((t) => (
            <button key={t} className="tab" aria-current={t === tab ? "page" : undefined} onClick={() => setTab(t)}>
              {t}
            </button>
          ))}
        </nav>
        <span className="notice">Synthetic data, not connected to SAP</span>
      </header>
      <main>
        {tab === "Inbox" && (
          <Inbox
            engine={engine}
            tickets={tickets}
            decisions={state.decisions}
            selectedId={selectedId}
            onSelect={setSelectedId}
            onAdd={addTicket}
            onTriaged={recordTriage}
            onDecide={decide}
          />
        )}
        {tab === "Metrics" && <Metrics state={state} />}
        {tab === "Runbooks" && <Runbooks runbooks={runbooksJson} />}
        {tab === "Audit log" && <AuditLog decisions={state.decisions} onReset={reset} />}
      </main>
    </>
  );
}
