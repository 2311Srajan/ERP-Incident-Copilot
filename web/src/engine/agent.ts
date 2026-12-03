// Port of engine/agent.py: an optional LLM triage agent (Gemini tool calling).
// It sees redacted text only, its tools are read-only, and an engineer still makes the decision.
import spec from "../../../data/agent.json";
import { type Engine, OOS } from "./triage";
import type { Triage } from "./types";

interface Part {
  text?: string;
  functionCall?: { name: string; args?: Record<string, string>; id?: string };
  functionResponse?: { name: string; response: object; id?: string };
}

interface Content {
  role?: string;
  parts?: Part[];
}

export type CallModel = (body: object) => Promise<Content>;

export interface AgentAnswer {
  label: string | null;
  priority: string;
  reason: string;
  reply: string;
  steps: string[];
}

export const gemini =
  (key: string): CallModel =>
  async (body) => {
    const response = await fetch(
      `https://generativelanguage.googleapis.com/v1beta/models/${spec.model}:generateContent`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json", "x-goog-api-key": key },
        body: JSON.stringify(body),
      },
    );
    if (!response.ok) throw new Error(`Gemini returned ${response.status}`);
    return (await response.json()).candidates?.[0]?.content ?? {};
  };

export async function runAgent(engine: Engine, text: string, call: CallModel): Promise<AgentAnswer | null> {
  const catalogue = [...engine.runbooks.values()].map((r) => `${r.id} [${r.module}] ${r.title}`).join("\n");
  const contents: Content[] = [{ role: "user", parts: [{ text: `TICKET:\n${engine.redact(text)}` }] }];
  const body = {
    systemInstruction: { parts: [{ text: spec.system + catalogue }] },
    contents,
    tools: [{ functionDeclarations: spec.tools }],
    toolConfig: { functionCallingConfig: { mode: "ANY" } },
  };
  const read = new Set<string>();
  const steps: string[] = [];

  function runTool(name: string, args: Record<string, string>): object {
    if (name === "search_incidents") {
      steps.push(`Searched: ${args.query ?? ""}`);
      return { incidents: engine.triage(args.query ?? "").similar };
    }
    if (name === "read_runbook") {
      const runbook = engine.runbooks.get(args.runbook_id);
      if (!runbook) return { error: "No such runbook" };
      read.add(runbook.id);
      steps.push(`Read runbook ${runbook.id}`);
      return { runbook };
    }
    return { error: "Unknown tool" };
  }

  for (let turn = 0; turn < spec.max_turns; turn++) {
    const content = await call(body);
    const calls = (content.parts ?? []).flatMap((p) => p.functionCall ?? []);
    if (!calls.length) return null;
    const responses: Part[] = [];
    for (const { name, args = {}, id } of calls) {
      let response: object;
      if (name === "submit_triage") {
        const label = args.runbook_id;
        const valid = read.has(label) || label === OOS || label === "UNKNOWN";
        if (valid && /^P[1-4]$/.test(args.priority) && args.reply) {
          const { priority, reason = "", reply } = args;
          return { label: label === "UNKNOWN" ? null : label, priority, reason, reply, steps };
        }
        response = { error: "Use a runbook id you have read, or OOS, or UNKNOWN, with a priority and a reply" };
      } else {
        response = runTool(name, args);
      }
      responses.push({ functionResponse: { name, response, ...(id && { id }) } });
    }
    // The model's turn goes back unchanged, because it can carry thought signatures.
    contents.push(content, { role: "user", parts: responses });
  }
  return null;
}

/** Put the agent's answer over the search engine's. It can add a review, never remove one. */
export function merge(engine: Engine, base: Triage, answer: AgentAnswer): Triage {
  const runbook = engine.runbooks.get(answer.label ?? "") ?? null;
  const outOfScope = answer.label === OOS;
  const baseLabel = base.outOfScope ? OOS : (base.runbook?.id ?? null);
  return {
    ...base,
    module: runbook?.module ?? (outOfScope ? "Out of scope" : "Unclassified"),
    priority: answer.priority,
    priorityReason: "Set by the AI agent",
    runbook,
    outOfScope,
    needsReview: base.needsReview || answer.label !== baseLabel,
    draftReply: answer.reply,
  };
}
