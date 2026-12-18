"""Validation helpers for LLM-generated, read-only Cypher."""

from __future__ import annotations

import json
import re
from typing import Any


class CypherValidationError(ValueError):
    """Raised when generated Cypher is unsafe or outside the supported subset."""


def extract_json_object(text: str) -> dict[str, Any]:
    """Parse a JSON object even when an LLM wraps it in a Markdown fence."""
    stripped = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", stripped, flags=re.I | re.S)
    if fenced:
        stripped = fenced.group(1).strip()
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("LLM response does not contain a JSON object")
    value = json.loads(stripped[start : end + 1])
    if not isinstance(value, dict):
        raise ValueError("LLM JSON response must be an object")
    return value


def clean_cypher(text: str) -> str:
    stripped = text.strip()
    fenced = re.search(r"```(?:cypher)?\s*(.*?)```", stripped, flags=re.I | re.S)
    if fenced:
        stripped = fenced.group(1).strip()
    stripped = re.sub(r"^cypher\s*:\s*", "", stripped, flags=re.I).strip()
    return stripped


def _without_string_literals(cypher: str) -> str:
    return re.sub(
        r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"",
        "''",
        cypher,
        flags=re.S,
    )


def validate_read_only_cypher(text: str, max_rows: int = 25) -> str:
    """Allow one read-only query and enforce a small numeric result limit."""
    cypher = clean_cypher(text)
    if not cypher:
        raise CypherValidationError("Cypher is empty")

    if cypher.endswith(";"):
        cypher = cypher[:-1].rstrip()
    if ";" in cypher:
        raise CypherValidationError("Multiple Cypher statements are not allowed")

    inspectable = _without_string_literals(cypher)
    if re.search(r"--|//|/\*|\*/", inspectable):
        raise CypherValidationError("Comments are not allowed in generated Cypher")
    if not re.match(r"(?is)^(?:MATCH|OPTIONAL\s+MATCH|WITH|UNWIND)\b", inspectable):
        raise CypherValidationError("Query must start with MATCH, WITH or UNWIND")
    if not re.search(r"(?i)\bRETURN\b", inspectable):
        raise CypherValidationError("Query must contain RETURN")

    forbidden = (
        "CREATE",
        "MERGE",
        "DELETE",
        "DETACH",
        "SET",
        "REMOVE",
        "DROP",
        "CALL",
        "LOAD",
        "FOREACH",
        "GRANT",
        "DENY",
        "ALTER",
    )
    for keyword in forbidden:
        if re.search(rf"(?i)\b{keyword}\b", inspectable):
            raise CypherValidationError(f"Forbidden Cypher keyword: {keyword}")

    limits = list(re.finditer(r"(?i)\bLIMIT\s+([^\s]+)", inspectable))
    for match in limits:
        raw_value = match.group(1)
        if not raw_value.isdigit():
            raise CypherValidationError("LIMIT must be a numeric literal")
        if int(raw_value) < 1 or int(raw_value) > max_rows:
            raise CypherValidationError(f"LIMIT must be between 1 and {max_rows}")
    if not limits:
        cypher = f"{cypher}\nLIMIT {max_rows}"
    return cypher
