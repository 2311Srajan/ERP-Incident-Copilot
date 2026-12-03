import { type FormEvent, useEffect, useMemo, useState } from "react";
import type { Engine } from "../engine/triage";
import type { Triage } from "../engine/types";
import type { Action, Decision } from "../store";
import { TriagePanel } from "./TriagePanel";

export interface InboxTicket {
  id: string;
  from: string;
  text: string;
}

interface Props {
  engine: Engine;
  tickets: InboxTicket[];
  decisions: Decision[];
  selectedId: string;
  onSelect: (id: string) => void;
  onAdd: (text: string) => void;
  onTriaged: (id: string, result: Triage, ms: number) => void;
  onDecide: (ticket: InboxTicket, result: Triage, action: Action, label: string | null) => void;
}

export function Inbox({ engine, tickets, decisions, selectedId, onSelect, onAdd, onTriaged, onDecide }: Props) {
  const [draft, setDraft] = useState("");
  const ticket = tickets.find((t) => t.id === selectedId) ?? tickets[0];
  const decision = decisions.find((d) => d.ticketId === ticket.id);

  // Memoised so that the open ticket's suggestion does not change when the engine learns from it.
  const { result, ms } = useMemo(() => {
    const start = performance.now();
    const result = engine.triage(ticket.text);
    return { result, ms: performance.now() - start };
  }, [engine, ticket]);

  useEffect(() => onTriaged(ticket.id, result, ms), [ticket.id, result]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (draft.trim().length < 3) return;
    onAdd(draft.trim());
    setDraft("");
  }

  return (
    <div className="inbox">
      <aside>
        <form onSubmit={submit}>
          <label htmlFor="new-ticket">New ticket</label>
          <textarea
            id="new-ticket"
            rows={3}
            maxLength={5000}
            placeholder="Paste a ticket in English or Hinglish"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
          <button className="primary" disabled={draft.trim().length < 3}>
            Triage ticket
          </button>
        </form>
        <ul className="ticket-list">
          {tickets.map((t) => {
            const done = decisions.find((d) => d.ticketId === t.id);
            return (
              <li key={t.id}>
                <button aria-current={t.id === ticket.id ? "true" : undefined} onClick={() => onSelect(t.id)}>
                  <span className="muted">
                    {t.id}, {t.from}
                    {done && <b> {done.action}</b>}
                  </span>
                  <span className="clip">{t.text}</span>
                </button>
              </li>
            );
          })}
        </ul>
      </aside>
      <TriagePanel
        key={ticket.id}
        engine={engine}
        ticket={ticket}
        result={result}
        decision={decision}
        onDecide={(action, label, final) => onDecide(ticket, final, action, label)}
      />
    </div>
  );
}
