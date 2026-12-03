import { expect, it } from "vitest";
import configJson from "../../data/engine_config.json";
import runbooksJson from "../../data/runbooks.json";
import trainJson from "../../data/tickets_train.json";
import { merge, runAgent } from "../src/engine/agent";
import { Engine } from "../src/engine/triage";

const engine = new Engine(runbooksJson, trainJson, configJson);
const submit = { priority: "P3", reason: "why", reply: "Hello" };

function fakeModel(...turns: [string, Record<string, string>][]) {
  const requests: string[] = [];
  const call = async (body: object) => {
    requests.push(JSON.stringify(body));
    const [name, args] = turns.length > 1 ? turns.shift()! : turns[0];
    return { role: "model", parts: [{ functionCall: { name, args } }] };
  };
  return { call, requests };
}

it("reads a runbook, then submits, and never sees personal data", async () => {
  const model = fakeModel(
    ["read_runbook", { runbook_id: "RB-MM-01" }],
    ["submit_triage", { runbook_id: "RB-MM-01", ...submit }],
  );
  const answer = await runAgent(engine, "PO stuck, mail a.b@example.com", model.call);
  expect(answer).toMatchObject({ label: "RB-MM-01", steps: ["Read runbook RB-MM-01"] });
  expect(model.requests.join()).not.toContain("a.b@example.com");
});

it("rejects a runbook it has not read", async () => {
  const model = fakeModel(["submit_triage", { runbook_id: "RB-MM-01", ...submit }]);
  expect(await runAgent(engine, "PO stuck", model.call)).toBeNull();
});

it("asks for review when the agent and the search engine disagree", () => {
  const base = engine.triage("IDoc status 51 for invoice");
  expect(base.needsReview).toBe(false);
  expect(merge(engine, base, { label: "RB-INT-01", steps: [], ...submit }).needsReview).toBe(false);
  expect(merge(engine, base, { label: "RB-MM-01", steps: [], ...submit }).needsReview).toBe(true);
});
