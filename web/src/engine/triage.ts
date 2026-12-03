// Port of engine/triage.py: kNN vote over past tickets and runbooks.
import { round, TfidfIndex } from "./index";
import { assignPriority, redact } from "./rules";
import { Normaliser } from "./text";
import type { Config, Runbook, Similar, Ticket, Triage } from "./types";

export const OOS = "OOS";
const OOS_REPLY =
  "This request does not look like an SAP issue, so we are passing it to the right team " +
  "(IT service desk, HR or Facilities). They will contact you directly.";
const UNKNOWN_REPLY =
  "We need a little more detail to help. Please share the transaction you were using, the document " +
  "number and the full error message.";

export class Engine {
  readonly runbooks: Map<string, Runbook>;
  readonly tickets: Ticket[];
  private normaliser: Normaliser;
  private docs: { text: string; label: string; ticket: Ticket | null }[] = [];
  private index!: TfidfIndex;

  constructor(runbooks: Runbook[], tickets: Ticket[], readonly config: Config) {
    this.runbooks = new Map(runbooks.map((r) => [r.id, r]));
    this.tickets = [...tickets];
    this.normaliser = new Normaliser(config, runbooks);
    this.build();
  }

  private build() {
    this.docs = this.tickets.map((ticket) => ({ text: ticket.text, label: ticket.runbook, ticket }));
    for (const r of this.runbooks.values()) {
      const text = [r.title, ...r.symptoms, r.root_cause, ...r.tcodes].join(" . ");
      this.docs.push({ text, label: r.id, ticket: null });
    }
    this.index = new TfidfIndex(this.normaliser, this.config.weights, this.docs.map((d) => d.text));
  }

  /** Add a human-approved ticket to the index. Text is redacted first. */
  learn(id: string, text: string, label: string, priority: string): Ticket {
    const module = this.runbooks.get(label)?.module ?? "Out of scope";
    const ticket = { id, template: id, text: this.redact(text), runbook: label, module, priority };
    this.tickets.push(ticket);
    this.build();
    return ticket;
  }

  redact(text: string): string {
    return redact(text, this.config.redaction);
  }

  replyFor(label: string | null): string {
    const body = label === OOS ? OOS_REPLY : (this.runbooks.get(label ?? "")?.user_reply ?? UNKNOWN_REPLY);
    return `Hello,\n\nThank you for reporting this. ${body}\n\nRegards,\nSAP Support`;
  }

  triage(text: string): Triage {
    const hits = this.index.search(text).filter((h) => h.similarity > 0);
    const votes = new Map<string, { weight: number; strongest: number }>();
    let total = 0;
    for (const { similarity, position } of hits.slice(0, this.config.k)) {
      const vote = votes.get(this.docs[position].label) ?? { weight: 0, strongest: 0 };
      vote.weight += similarity * similarity;
      vote.strongest = Math.max(vote.strongest, similarity);
      votes.set(this.docs[position].label, vote);
      total += similarity * similarity;
    }
    const ranked = [...votes].sort(
      ([a, x], [b, y]) => round(y.weight, 9) - round(x.weight, 9) || (a < b ? -1 : 1),
    );
    let label: string | null = null;
    let confidence = 0;
    if (ranked.length) {
      const [top, vote] = ranked[0];
      label = top;
      confidence = round((vote.weight / total) * Math.min(1, vote.strongest / this.config.strength_ref), 6);
    }

    const runbook = this.runbooks.get(label ?? "") ?? null;
    const outOfScope = label === OOS;
    const [priority, priorityReason] = outOfScope
      ? ["P4", "Not an SAP ticket"]
      : assignPriority(text, this.config.priority_rules, runbook?.default_priority ?? "P3");
    return {
      module: outOfScope ? "Out of scope" : (runbook?.module ?? "Unclassified"),
      priority,
      priorityReason,
      runbook,
      outOfScope,
      confidence,
      needsReview: confidence < this.config.threshold,
      tcodesFound: this.normaliser.extractTcodes(text),
      errorsFound: this.normaliser.extractErrors(text),
      similar: this.similar(hits),
      draftReply: this.replyFor(label),
    };
  }

  private similar(hits: { similarity: number; position: number }[]): Similar[] {
    const similar: Similar[] = [];
    const seen = new Set<string>();
    for (const { similarity, position } of hits) {
      const ticket = this.docs[position].ticket;
      if (!ticket || seen.has(ticket.template)) continue;
      seen.add(ticket.template);
      similar.push({ id: ticket.id, text: ticket.text, runbook: ticket.runbook, similarity });
      if (similar.length === 3) break;
    }
    return similar;
  }
}
