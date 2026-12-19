#!/usr/bin/env bash
# Import the tools and the agent into the active watsonx Orchestrate environment.
# First: pip install ibm-watsonx-orchestrate==2.20.0, then `orchestrate env add` and `orchestrate env activate`.
set -euo pipefail
cd "$(dirname "$0")/.."
package=$(python3 orchestrate/build.py)
orchestrate tools import -k python -f "$package/triage_tools.py" -p "$package" -r "$package/requirements.txt"
orchestrate agents import -f orchestrate/agents/sap_ticket_agent.yaml
orchestrate agents list
