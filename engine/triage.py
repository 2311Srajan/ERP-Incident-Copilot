"""Triage: kNN vote over past tickets and runbooks. Mirrored in web/src/engine/triage.ts."""
import json
from pathlib import Path

from .index import TfidfIndex
from .priority import assign_priority
from .redact import redact
from .text import Normaliser

DATA = Path(__file__).resolve().parent.parent / "data"
OOS = "OOS"
OOS_REPLY = ("This request does not look like an SAP issue, so we are passing it to the right team "
             "(IT service desk, HR or Facilities). They will contact you directly.")
UNKNOWN_REPLY = ("We need a little more detail to help. Please share the transaction you were using, the document "
                 "number and the full error message.")


class Engine:
    def __init__(self, runbooks, tickets, config):
        self.config = config
        self.runbooks = {r["id"]: r for r in runbooks}
        self.tickets = list(tickets)
        self.normaliser = Normaliser(config, runbooks)
        self._build()

    def _build(self):
        self.docs = [(t["text"], t["runbook"], t) for t in self.tickets]
        for r in self.runbooks.values():
            text = " . ".join([r["title"], *r["symptoms"], r["root_cause"], *r["tcodes"]])
            self.docs.append((text, r["id"], None))
        self.index = TfidfIndex(self.normaliser, self.config["weights"], [d[0] for d in self.docs])

    def learn(self, ticket_id, text, label, priority):
        """Add a human-approved ticket to the index. Text is redacted first."""
        module = self.runbooks[label]["module"] if label in self.runbooks else "Out of scope"
        ticket = {"id": ticket_id, "template": ticket_id, "text": self.redact(text),
                  "runbook": label, "module": module, "priority": priority}
        self.tickets.append(ticket)
        self._build()
        return ticket

    def redact(self, text):
        return redact(text, self.config["redaction"])

    def triage(self, text):
        hits = [h for h in self.index.search(text) if h[0] > 0]
        votes, strongest, total = {}, {}, 0.0
        for similarity, position in hits[:self.config["k"]]:
            label = self.docs[position][1]
            weight = similarity * similarity
            votes[label] = votes.get(label, 0.0) + weight
            strongest[label] = max(strongest.get(label, 0.0), similarity)
            total += weight
        label, confidence = None, 0.0
        if votes:
            label = min(votes, key=lambda v: (-round(votes[v], 9), v))
            strength = min(1.0, strongest[label] / self.config["strength_ref"])
            confidence = round(votes[label] / total * strength, 6)

        runbook = self.runbooks.get(label)
        out_of_scope = label == OOS
        if out_of_scope:
            module, priority, reason, reply = "Out of scope", "P4", "Not an SAP ticket", OOS_REPLY
        else:
            module = runbook["module"] if runbook else "Unclassified"
            priority, reason = assign_priority(
                text, self.config["priority_rules"], runbook["default_priority"] if runbook else "P3")
            reply = runbook["user_reply"] if runbook else UNKNOWN_REPLY
        return {
            "module": module,
            "priority": priority,
            "priority_reason": reason,
            "runbook_id": runbook["id"] if runbook else None,
            "out_of_scope": out_of_scope,
            "confidence": confidence,
            "needs_review": confidence < self.config["threshold"],
            "tcodes_found": self.normaliser.extract_tcodes(text),
            "errors_found": self.normaliser.extract_errors(text),
            "similar": self._similar(hits),
            "draft_reply": f"Hello,\n\nThank you for reporting this. {reply}\n\nRegards,\nSAP Support",
        }

    def _similar(self, hits):
        """Top 3 past tickets, at most one per template so near-duplicates do not fill the list."""
        similar, seen = [], set()
        for similarity, position in hits:
            ticket = self.docs[position][2]
            if ticket is None or ticket["template"] in seen:
                continue
            seen.add(ticket["template"])
            similar.append({"id": ticket["id"], "text": ticket["text"], "runbook": ticket["runbook"],
                            "similarity": similarity})
            if len(similar) == 3:
                break
        return similar


def load_engine():
    def read(name):
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    return Engine(read("runbooks.json"), read("tickets_train.json"), read("engine_config.json"))
