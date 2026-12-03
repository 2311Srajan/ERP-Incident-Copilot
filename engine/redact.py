"""Rule-based PII redaction, applied before text is stored or sent to an LLM."""
import re


def redact(text, rules):
    for rule in rules:
        flags = re.ASCII | (re.IGNORECASE if rule["ignore_case"] else 0)
        text = re.sub(rule["pattern"], rule["replace"].replace("$1", r"\g<1>"), text, flags=flags)
    return text
