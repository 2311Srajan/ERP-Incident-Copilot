"""Evaluate document intake: digital PDF, scanned image and scanned PDF versions of the 60 held-out tickets.

For each format it reports
  - extraction quality: character error rate (CER) and word error rate (WER) of the Description,
    and how often the Ticket ID field was read exactly;
  - triage on the extracted text, next to triage on the clean text;
  - agreement: how often the document gives the same runbook as the clean text;
  - extraction latency.
Run `python scripts/make_documents.py` first. Writes reports/eval_ocr_results.json.
`--set 2` runs on the second held-out set (data/tickets_eval2.json), untouched while writing the OCR code.
"""
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from engine import load_engine  # noqa: E402
from engine.ingest import extract  # noqa: E402
from eval import rate, row, score  # noqa: E402

FORMATS = {"digital_pdf": "{id}.pdf", "scanned_image": "{id}_scan.jpg", "scanned_pdf": "{id}_scan.pdf"}


def levenshtein(a, b):
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def norm(s):
    return " ".join(s.lower().split())


def main():
    engine = load_engine()
    second = sys.argv[1:] == ["--set", "2"]
    tickets = json.loads((ROOT / ("data/tickets_eval2.json" if second else "data/tickets_eval.json"))
                         .read_text(encoding="utf-8"))
    docs = ROOT / ("data/documents2" if second else "data/documents")
    suffix = "_set2" if second else ""
    if not docs.exists():
        sys.exit("Run python scripts/make_documents.py first (add --set 2 for the second set)")

    clean_rows = [row(t, engine.triage(t["text"])) for t in tickets]
    results = {"data": "SYNTHETIC", "tickets": len(tickets), "clean_text": score(clean_rows), "formats": {}}
    examples = []

    for fmt, pattern in FORMATS.items():
        rows, lat, char_err, chars, word_err, words, id_ok, confs = [], [], 0, 0, 0, 0, 0, []
        same = 0
        for t, clean in zip(tickets, clean_rows):
            data = (docs / pattern.format(id=t["id"])).read_bytes()
            start = time.perf_counter()
            doc = extract(data, pattern.format(id=t["id"]))
            lat.append((time.perf_counter() - start) * 1000)
            got, want = norm(doc["fields"].get("Description", doc["text"])), norm(t["text"])
            char_err += levenshtein(got, want)
            chars += len(want)
            word_err += levenshtein(got.split(), want.split())
            words += len(want.split())
            id_ok += doc["fields"].get("Ticket ID", "").strip() == t["id"]
            if doc["ocr_confidence"] is not None:
                confs.append(doc["ocr_confidence"])
            r = row(t, engine.triage(doc["text"]))
            same += r["predicted"] == clean["predicted"]
            if r["predicted"] != clean["predicted"]:
                examples.append({"format": fmt, "id": t["id"], "truth": t["text"], "extracted": doc["text"],
                                 "clean_prediction": clean["predicted"], "document_prediction": r["predicted"]})
            rows.append(r)
        results["formats"][fmt] = {
            "method": doc["method"],
            "cer": round(char_err / chars, 4), "wer": round(word_err / words, 4),
            "ticket_id_exact": rate(id_ok, len(tickets)),
            "same_runbook_as_clean_text": rate(same, len(tickets)),
            "mean_ocr_confidence": round(statistics.mean(confs), 3) if confs else None,
            "extraction_latency_ms": {"p50": round(statistics.median(lat), 1),
                                      "p95": round(statistics.quantiles(lat, n=20)[18], 1)},
            **score(rows),
        }

    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / f"reports/eval_ocr_results{suffix}.json").write_text(json.dumps(results, indent=2) + "\n")
    (ROOT / f"reports/eval_ocr_disagreements{suffix}.json").write_text(json.dumps(examples, indent=1) + "\n")

    c = results["clean_text"]["runbook_top1_accuracy"]
    print(f"Document intake on {len(tickets)} SYNTHETIC held-out tickets. Clean-text runbook accuracy "
          f"{c['value']:.1%} ({c['hits']}/{c['n']})\n")
    print(f"{'Format':<15}{'CER':>7}{'WER':>7}{'ID read':>9}{'Same RB':>9}{'Runbook':>9}{'p50 ms':>9}{'p95 ms':>9}")
    for fmt, m in results["formats"].items():
        print(f"{fmt:<15}{m['cer']:>7.2%}{m['wer']:>7.2%}{m['ticket_id_exact']['value']:>9.1%}"
              f"{m['same_runbook_as_clean_text']['value']:>9.1%}{m['runbook_top1_accuracy']['value']:>9.1%}"
              f"{m['extraction_latency_ms']['p50']:>9}{m['extraction_latency_ms']['p95']:>9}")
    print(f"\n{len(examples)} runbook disagreements written to reports/eval_ocr_disagreements{suffix}.json")


if __name__ == "__main__":
    main()
