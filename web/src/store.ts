import type { Ticket } from "./engine/types";

export type Action = "approved" | "edited" | "escalated";

/** One triaged ticket. Holds no ticket text, so it carries no personal data. */
export interface TriageRecord {
  module: string;
  priority: string;
  ms: number;
}

export interface Decision {
  ticketId: string;
  time: string;
  action: Action;
  text: string; // redacted
  label: string; // runbook title, "Out of scope" or "Unclassified"
  priority: string;
  confidence: number;
  team: string | null;
}

export interface State {
  triaged: Record<string, TriageRecord>;
  decisions: Decision[];
  learned: Ticket[];
}

const KEY = "erp-incident-copilot-v1";
export const emptyState: State = { triaged: {}, decisions: [], learned: [] };

export function loadState(): State {
  try {
    const saved = localStorage.getItem(KEY);
    return saved ? { ...emptyState, ...JSON.parse(saved) } : emptyState;
  } catch {
    return emptyState;
  }
}

export function saveState(state: State) {
  try {
    localStorage.setItem(KEY, JSON.stringify(state));
  } catch {
    // Storage is full or blocked: the app still works for this visit.
  }
}
