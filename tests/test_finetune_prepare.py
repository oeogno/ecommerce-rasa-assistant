from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


MODULE_PATH = Path(__file__).resolve().parents[1] / "finetune" / "prepare_dataset.py"
SPEC = importlib.util.spec_from_file_location("prepare_dataset", MODULE_PATH)
assert SPEC and SPEC.loader
prepare_dataset = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(prepare_dataset)


def test_instruction_record_is_normalized() -> None:
    record = prepare_dataset.normalize_record(
        {"instruction": "查询订单", "input": "1234567890", "output": 'start flow("query_order")'},
        1,
    )
    assert record["messages"][0]["role"] == "user"
    assert "1234567890" in record["messages"][0]["content"]


def test_record_without_rasa_command_is_rejected() -> None:
    with pytest.raises(ValueError, match="no supported Rasa command"):
        prepare_dataset.normalize_record(
            {"instruction": "你好", "output": "你好，很高兴见到你"},
            2,
        )
