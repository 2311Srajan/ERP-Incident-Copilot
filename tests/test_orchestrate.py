"""Checks the tools and the agent with IBM's own toolkit. No IBM account is needed."""
import sys
from pathlib import Path

import pytest

pytest.importorskip("ibm_watsonx_orchestrate")
from ibm_watsonx_orchestrate.agent_builder.agents import Agent  # noqa: E402
from ibm_watsonx_orchestrate.cli.commands.tools.tools_controller import import_python_tool  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from orchestrate.build import build  # noqa: E402


@pytest.fixture(scope="module")
def tools(tmp_path_factory):
    package = build(tmp_path_factory.mktemp("package") / "sap_triage")
    found = import_python_tool(str(package / "triage_tools.py"), str(package / "requirements.txt"),
                               package_root=str(package))
    return {t.__tool_spec__.name: t for t in found}


def test_agent_spec_is_valid_and_its_tools_exist(tools):
    agent = Agent.from_spec(str(ROOT / "orchestrate/agents/sap_ticket_agent.yaml"))
    assert set(agent.tools) == set(tools) == {"triage_ticket", "get_runbook"}


def test_tools_are_read_only_and_described(tools):
    for t in tools.values():
        assert t.__tool_spec__.permission == "read_only" and t.__tool_spec__.description
        assert t.__tool_spec__.input_schema.required


def test_triage_then_runbook(tools):
    result = tools["triage_ticket"](ticket_text="IDoc status 51 for invoice, please check").content
    assert result["runbook_id"] == "RB-INT-01" and result["needs_review"] is False
    assert tools["get_runbook"](runbook_id=result["runbook_id"]).content["steps"]


def test_bad_input_gives_an_error_not_a_crash(tools):
    assert "error" in tools["triage_ticket"](ticket_text=" ").content
    assert "error" in tools["get_runbook"](runbook_id="RB-XX-99").content
