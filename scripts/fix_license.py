"""Remove accidental whitespace from RASA_LICENSE inside .env."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
env_path = ROOT / ".env"

lines = env_path.read_text(encoding="utf-8").splitlines()
changed = False
for index, line in enumerate(lines):
    if line.startswith("RASA_LICENSE="):
        value = line.split("=", 1)[1]
        cleaned = re.sub(r"\s+", "", value)
        if cleaned != value:
            lines[index] = f"RASA_LICENSE={cleaned}"
            changed = True
        print(f"whitespace_removed: {len(value) - len(cleaned)}")
        print(f"final_length: {len(cleaned)}")
        break
else:
    print("RASA_LICENSE is missing.")
    raise SystemExit(1)

if changed:
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Updated .env")
else:
    print(".env unchanged")
