"""watsonx Orchestrate tools for SAP ticket triage. Both tools only read; neither can approve a ticket."""
from ibm_watsonx_orchestrate.agent_builder.tools import ToolPermission, tool

from engine import load_engine

ENGINE = load_engine()


@tool(permission=ToolPermission.READ_ONLY)
def triage_ticket(ticket_text: str) -> dict:
    """Suggest the SAP module, priority, runbook and a draft reply for one support ticket.

    Args:
        ticket_text (str): The user's ticket, in their own words.

    Returns:
        dict: The suggestion, its confidence (0 to 1) and needs_review, which is true when an engineer must check it.
    """
    if not ticket_text.strip():
        return {"error": "The ticket is empty. Ask the user what went wrong."}
    result = ENGINE.triage(ticket_text)
    keys = ("module", "priority", "priority_reason", "runbook_id", "out_of_scope", "confidence", "needs_review",
            "draft_reply")
    return {k: result[k] for k in keys}


@tool(permission=ToolPermission.READ_ONLY)
def get_runbook(runbook_id: str) -> dict:
    """Get the steps, T-codes and escalation team of one runbook.

    Args:
        runbook_id (str): The runbook id returned by triage_ticket, for example RB-MM-01.

    Returns:
        dict: The runbook, or an error if the id does not exist.
    """
    runbook = ENGINE.runbooks.get(runbook_id.strip().upper())
    if runbook is None:
        return {"error": f"No runbook with id {runbook_id}."}
    return {k: runbook[k] for k in ("id", "title", "root_cause", "steps", "tcodes", "escalation_team")}
