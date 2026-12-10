"""Batch ETL for ticket documents: extract (PDF/OCR), transform (redact + triage), check, load.

Plain Python, so it runs and is tested without Airflow. dags/erp_ticket_intake.py schedules it in Airflow.
"""
from .etl import check_quality, extract_inbox, load, transform

__all__ = ["extract_inbox", "transform", "check_quality", "load"]
