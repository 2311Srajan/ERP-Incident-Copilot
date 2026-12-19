#!/usr/bin/env bash
# Deploy the SAP ticket agent to your own watsonx Orchestrate instance and ask it one test question.
# It asks for the service instance URL and then, hidden, for the API key. This script stores neither
# in the repository. Both are in Orchestrate under your profile icon > Settings > API details.
set -euo pipefail
cd "$(dirname "$0")/.."
env_name=${ORCHESTRATE_ENV:-erp-trial}
agent=sap_ticket_agent

python=""
for candidate in python3.13 python3.12 python3.11 python3; do
  if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(not (3, 11) <= sys.version_info < (3, 15))'; then
    python=$candidate
    break
  fi
done
if [ -z "$python" ]; then
  echo "Python 3.11 to 3.14 is needed. On a Mac: brew install python@3.13" >&2
  exit 1
fi

venv=var/orchestrate/venv
if [ ! -x "$venv/bin/orchestrate" ]; then
  echo "Installing IBM's developer kit (a few minutes the first time)..."
  "$python" -m venv "$venv"
  "$venv/bin/pip" install -q ibm-watsonx-orchestrate==2.20.0
fi
export PATH="$PWD/$venv/bin:$PATH"

if orchestrate env list 2>/dev/null | grep -qw -- "$env_name"; then
  orchestrate env activate "$env_name"
else
  read -r -p "Service instance URL: " url
  case $url in
    https://*.cloud.ibm.com/*) type=ibm_iam ;;
    https://*) type=mcsp ;;
    *) echo "The URL must start with https://" >&2; exit 1 ;;
  esac
  orchestrate env add -n "$env_name" -u "$url" --type "$type" --activate
fi

package=$("$python" orchestrate/build.py)
orchestrate tools import -k python -f "$package/triage_tools.py" -p "$package" -r "$package/requirements.txt"
orchestrate agents import -f "orchestrate/agents/$agent.yaml"
orchestrate agents deploy -n "$agent"
orchestrate agents list

echo "Test question:"
orchestrate chat ask -n "$agent" -r "IDoc status 51 for invoice, please check"
