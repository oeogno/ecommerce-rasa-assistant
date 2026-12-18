"""Validate real Rasa JSONL data, deduplicate it, and create deterministic splits."""

from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path
from typing import Any

COMMAND_RE = re.compile(
    r"(?i)\b(?:start\s+flow|set\s*slot|collect\s+information|cancel\s+flow|clarify)\s*\("
)


def _message_text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("message content must be a non-empty string")
    return content.strip()


def normalize_record(raw: dict[str, Any], line_number: int) -> dict[str, Any]:
    messages = raw.get("messages")
    if messages is not None:
        if not isinstance(messages, list) or len(messages) < 2:
            raise ValueError(f"line {line_number}: messages must contain at least two items")
        normalized = []
        for message in messages:
            role = str(message.get("role") or "")
            if role not in {"system", "user", "assistant"}:
                raise ValueError(f"line {line_number}: invalid role {role!r}")
            normalized.append({"role": role, "content": _message_text(message)})
        if normalized[-1]["role"] != "assistant":
            raise ValueError(f"line {line_number}: final message must be assistant")
        output = normalized[-1]["content"]
    else:
        instruction = str(raw.get("instruction") or "").strip()
        extra_input = str(raw.get("input") or "").strip()
        output = str(raw.get("output") or "").strip()
        if not instruction or not output:
            raise ValueError(f"line {line_number}: instruction and output are required")
        user_text = instruction + (f"\n{extra_input}" if extra_input else "")
        normalized = [
            {"role": "user", "content": user_text},
            {"role": "assistant", "content": output},
        ]
    if not COMMAND_RE.search(output):
        raise ValueError(f"line {line_number}: assistant output has no supported Rasa command")
    return {"messages": normalized}


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    with args.input.open("r", encoding="utf-8-sig") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            raw = json.loads(line)
            record = normalize_record(raw, line_number)
            fingerprint = json.dumps(record, ensure_ascii=False, sort_keys=True)
            if fingerprint not in seen:
                seen.add(fingerprint)
                records.append(record)
    if len(records) < 3:
        raise ValueError("At least three unique records are required for train/validation/test splits")

    random.Random(args.seed).shuffle(records)
    validation_count = max(1, round(len(records) * 0.05))
    test_count = max(1, round(len(records) * 0.05))
    train_count = len(records) - validation_count - test_count
    if train_count < 1:
        raise ValueError("Not enough records for a non-empty training split")

    validation = records[:validation_count]
    test = records[validation_count : validation_count + test_count]
    train = records[validation_count + test_count :]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(args.output_dir / "train.jsonl", train)
    write_jsonl(args.output_dir / "validation.jsonl", validation)
    write_jsonl(args.output_dir / "test.jsonl", test)
    print(
        json.dumps(
            {"unique": len(records), "train": len(train), "validation": len(validation), "test": len(test)},
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
