import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { Engine, OOS } from "../src/engine/triage";

const read = (path: string) => JSON.parse(readFileSync(new URL(`../../${path}`, import.meta.url), "utf-8"));
const build = () =>
  new Engine(read("data/runbooks.json"), read("data/tickets_train.json"), read("data/engine_config.json"));
const engine = build();

describe("parity with the Python engine on the held-out set", () => {
  const predictions = new Map(read("reports/eval_predictions.json").map((p: { id: string }) => [p.id, p]));

  it.each(read("data/tickets_eval.json") as { id: string; text: string }[])("$id", ({ id, text }) => {
    const r = engine.triage(text);
    const expected = predictions.get(id) as Record<string, unknown>;
    expect({
      predicted: r.outOfScope ? OOS : (r.runbook?.id ?? null),
      module: r.module,
      priority: r.priority,
      needs_review: r.needsReview,
    }).toEqual({
      predicted: expected.predicted,
      module: expected.module,
      priority: expected.priority,
      needs_review: expected.needs_review,
    });
    expect(r.confidence).toBeCloseTo(expected.confidence as number, 5);
  });
});

describe("engine", () => {
  it("redacts personal data and keeps SAP references", () => {
    const text = "PO 4500012345 M7 021, call 98765 43210 or a.b@example.com. My name is Ravi Kumar";
    expect(engine.redact(text)).toBe("PO 4500012345 M7 021, call [PHONE] or [EMAIL]. My name is [NAME]");
  });

  it("learns from an approved ticket", () => {
    const fresh = build();
    const text = "zorblatt widget flickers";
    expect(fresh.triage(text).needsReview).toBe(true);
    fresh.learn("FB-1", text, "RB-BC-02", "P3");
    expect(fresh.triage(text).runbook?.id).toBe("RB-BC-02");
  });
});
