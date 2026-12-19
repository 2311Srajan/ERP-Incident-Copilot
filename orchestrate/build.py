"""Collect the tool, the engine and its data in one folder that watsonx Orchestrate can upload."""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "var/orchestrate/sap_triage"


def build(out=OUT):
    shutil.rmtree(out, ignore_errors=True)
    (out / "data").mkdir(parents=True)
    (out / "engine").mkdir()
    for name in ("__init__", "index", "priority", "redact", "text", "triage"):
        shutil.copy(ROOT / f"engine/{name}.py", out / "engine")
    for name in ("runbooks", "tickets_train", "engine_config"):
        shutil.copy(ROOT / f"data/{name}.json", out / "data")
    shutil.copy(ROOT / "orchestrate/tools/triage_tools.py", out)
    (out / "requirements.txt").write_text("")
    return out


if __name__ == "__main__":
    print(build())
