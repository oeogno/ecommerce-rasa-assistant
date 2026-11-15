"""Print structural diagnostics for RASA_LICENSE without revealing the key."""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
env_path = ROOT / ".env"

lines = env_path.read_text(encoding="utf-8").splitlines()
matches = [line for line in lines if line.startswith("RASA_LICENSE=")]
print(f"RASA_LICENSE lines: {len(matches)}")

if not matches:
    print("RASA_LICENSE is missing.")
    raise SystemExit(1)

value = matches[0].split("=", 1)[1].strip()
print(f"length: {len(value)}")
print(f"starts_with_eyJ: {value.startswith('eyJ')}")
print(f"dot_count: {value.count('.')}")
print(f"jwt_shape: {bool(re.fullmatch(r'[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+', value))}")
print(f"starts_quote: {value[:1] in {'\"', chr(39)}}")
print(f"ends_quote: {value[-1:] in {'\"', chr(39)}}")
print(f"has_space: {' ' in value}")
print(f"has_tab: {chr(9) in value}")
print(f"has_backslash: {chr(92) in value}")
print(f"has_brace: {'{' in value or '}' in value}")
print(f"has_double_prefix: {'RASA_LICENSE=' in value}")
print(f"has_bearer: {value.startswith('Bearer ')}")
print(f"has_non_ascii: {any(ord(c) > 127 for c in value)}")
print(f"has_equals_padding: {'=' in value}")

if value.startswith("{"):
    try:
        data = json.loads(value)
        print(f"json_keys: {sorted(data) if isinstance(data, dict) else type(data).__name__}")
    except json.JSONDecodeError as exc:
        print(f"json_parse_error: {exc.msg} at position {exc.pos}")

parts = value.split(".")
if len(parts) == 3:
    for index, part in enumerate(parts):
        try:
            padded = part + "=" * (-len(part) % 4)
            decoded = base64.urlsafe_b64decode(padded)
            print(f"jwt_part_{index}: base64url OK, {len(decoded)} bytes")
        except Exception as exc:  # noqa: BLE001
            print(f"jwt_part_{index}: base64url ERROR {type(exc).__name__}")
