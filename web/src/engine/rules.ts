// Port of engine/priority.py and engine/redact.py. The rules live in data/engine_config.json.
import type { PriorityRule, RedactionRule } from "./types";

export function assignPriority(text: string, rules: PriorityRule[], fallback: string): [string, string] {
  const flat = text.toLowerCase().replace(/\s+/g, " ");
  for (const rule of rules) {
    if (!new RegExp(rule.pattern).test(flat)) continue;
    // An "urgent" rule may raise the priority but never lower it.
    if (rule.priority !== "P4" && fallback < rule.priority) continue;
    return [rule.priority, rule.reason];
  }
  return [fallback, "Runbook default"];
}

export function redact(text: string, rules: RedactionRule[]): string {
  return rules.reduce((t, r) => t.replace(new RegExp(r.pattern, r.ignore_case ? "gi" : "g"), r.replace), text);
}
