"""Airflow DAG: daily ETL of ticket documents (PDFs and scans) into triaged, redacted records.

extract (pypdf / Tesseract OCR) -> transform (redact + triage) -> quality gate -> load (dated partition)

Tasks pass only file paths through XCom; the data itself is staged as JSON under ERP_PIPELINE_DIR.
Settings, from the environment:
  ERP_INBOX_DIR     folder of incoming documents (default: data/documents, made by scripts/make_documents.py)
  ERP_PIPELINE_DIR  staging and output folder (default: var/pipeline)
All data is SYNTHETIC.
"""
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

from airflow.sdk import dag, task

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

INBOX = os.environ.get("ERP_INBOX_DIR", str(ROOT / "data/documents"))
WORK = Path(os.environ.get("ERP_PIPELINE_DIR", str(ROOT / "var/pipeline")))


@dag(
    dag_id="erp_ticket_intake",
    schedule="@daily",
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=2)},
    tags=["etl", "ocr", "erp"],
    doc_md=__doc__,
)
def erp_ticket_intake():
    @task
    def extract(ds=None):
        from pipeline import extract_inbox

        return extract_inbox(INBOX, WORK / "staging" / ds / "extracted.json")

    @task
    def transform(extracted_path, ds=None):
        from pipeline import transform as run_transform

        return run_transform(extracted_path, WORK / "staging" / ds / "transformed.json")

    @task
    def quality_gate(transformed_path):
        from pipeline import check_quality

        return check_quality(transformed_path)

    @task
    def load(transformed_path, stats, ds=None):
        from pipeline import load as run_load

        return run_load(transformed_path, stats, WORK / "warehouse", ds)

    transformed = transform(extract())
    load(transformed, quality_gate(transformed))


erp_ticket_intake()
