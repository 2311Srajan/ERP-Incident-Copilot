"""Optional LLM triage agent (Gemini tool calling). Mirrored in web/src/engine/agent.ts.

The agent sees redacted text only, its tools are read-only, and an engineer still makes the decision.
"""
import json
import os
import ssl
import urllib.request

import certifi

from .triage import DATA, OOS

SPEC = json.loads((DATA / "agent.json").read_text(encoding="utf-8"))
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{SPEC['model']}:generateContent"
TLS = ssl.create_default_context(cafile=certifi.where())  # python.org builds on macOS ship no certificates


def call_gemini(body):
    """One model turn. Raises OSError when the request fails."""
    request = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={
        "Content-Type": "application/json", "x-goog-api-key": os.environ.get("GEMINI_API_KEY", "")})
    with urllib.request.urlopen(request, timeout=60, context=TLS) as response:
        candidates = json.load(response).get("candidates") or [{}]
    return candidates[0].get("content", {})


def run_agent(engine, text, call=call_gemini, search=None):
    """Return the agent's triage, or None when it does not reach a valid answer."""
    search = search or (lambda query: engine.triage(query)["similar"])
    catalogue = "\n".join(f"{r['id']} [{r['module']}] {r['title']}" for r in engine.runbooks.values())
    contents = [{"role": "user", "parts": [{"text": "TICKET:\n" + engine.redact(text)}]}]
    body = {
        "systemInstruction": {"parts": [{"text": SPEC["system"] + catalogue}]},
        "contents": contents,
        "tools": [{"functionDeclarations": SPEC["tools"]}],
        "toolConfig": {"functionCallingConfig": {"mode": "ANY"}},
    }
    read, steps = set(), []

    def use_tool(name, args):
        runbook_id = args.get("runbook_id")
        if name == "search_incidents":
            steps.append(f"Searched: {args.get('query', '')}")
            return {"incidents": search(str(args.get("query", "")))}
        if name == "read_runbook":
            if runbook_id not in engine.runbooks:
                return {"error": "No such runbook"}
            read.add(runbook_id)
            steps.append(f"Read runbook {runbook_id}")
            return {"runbook": engine.runbooks[runbook_id]}
        return {"error": "Unknown tool"}

    for _ in range(SPEC["max_turns"]):
        content = call(body)
        calls = [p["functionCall"] for p in content.get("parts", []) if "functionCall" in p]
        if not calls:
            return None
        responses = []
        for c in calls:
            name, args = c["name"], c.get("args", {})
            if name == "submit_triage":
                label = args.get("runbook_id")
                valid = label in read or label in (OOS, "UNKNOWN")
                if valid and args.get("priority") in ("P1", "P2", "P3", "P4") and args.get("reply"):
                    return {"label": None if label == "UNKNOWN" else label, "priority": args["priority"],
                            "reason": args.get("reason", ""), "reply": args["reply"], "steps": steps}
                result = {"error": "Use a runbook id you have read, or OOS, or UNKNOWN, with a priority and a reply"}
            else:
                result = use_tool(name, args)
            response = {"name": name, "response": result}
            if "id" in c:
                response["id"] = c["id"]
            responses.append({"functionResponse": response})
        # The model's turn goes back unchanged, because it can carry thought signatures.
        contents += [content, {"role": "user", "parts": responses}]
    return None


def merge(engine, base, answer):
    """Put the agent's answer over the search engine's. It can add a review, never remove one."""
    label = answer["label"]
    runbook = engine.runbooks.get(label)
    base_label = OOS if base["out_of_scope"] else base["runbook_id"]
    return {
        **base,
        "module": runbook["module"] if runbook else "Out of scope" if label == OOS else "Unclassified",
        "priority": answer["priority"],
        "priority_reason": "Set by the AI agent",
        "runbook_id": runbook["id"] if runbook else None,
        "out_of_scope": label == OOS,
        "needs_review": base["needs_review"] or label != base_label,
        "draft_reply": answer["reply"],
    }
