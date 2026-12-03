"""Rule-based priority: the first matching rule wins, else the runbook default."""
import re


def assign_priority(text, rules, default):
    flat = re.sub(r"\s+", " ", text.lower())
    for rule in rules:
        if re.search(rule["pattern"], flat, re.ASCII):
            # An "urgent" rule may raise the priority but never lower it.
            if rule["priority"] != "P4" and default < rule["priority"]:
                continue
            return rule["priority"], rule["reason"]
    return default, "Runbook default"
