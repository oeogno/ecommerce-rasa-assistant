"""Real HTTP end-to-end regression checks for a running local assistant."""

from __future__ import annotations

import argparse
import sys
import uuid
from dataclasses import dataclass, field

import httpx


@dataclass
class Check:
    name: str
    messages: list[str]
    required: tuple[str, ...]
    final_required: tuple[str, ...] = ()
    stop_when: tuple[str, ...] = ()
    forbidden: tuple[str, ...] = (
        "don't have access to a knowledge base",
        "抱歉，我暂时无法回答这个问题",
    )
    write: bool = False
    failures: list[str] = field(default_factory=list)


def run_check(client: httpx.Client, base_url: str, check: Check) -> bool:
    session_id = f"e2e-{check.name}-{uuid.uuid4().hex[:10]}"
    text = ""
    try:
        for message in check.messages:
            response = client.post(
                f"{base_url}/api/chat",
                json={"session_id": session_id, "message": message},
            )
            response.raise_for_status()
            messages = response.json().get("messages") or []
            text = "\n".join(str(item.get("text") or "") for item in messages)
            print(f"[{check.name}] USER: {message}\nBOT: {text}\n")
            if check.stop_when and all(part in text for part in check.stop_when):
                break
        for expected in check.required:
            if expected not in text:
                check.failures.append(f"missing expected text: {expected}")
        for expected in check.final_required:
            if expected not in text:
                check.failures.append(f"missing final-turn text: {expected}")
        for forbidden in check.forbidden:
            if forbidden in text:
                check.failures.append(f"unexpected fallback text: {forbidden}")
    except Exception as exc:  # noqa: BLE001
        check.failures.append(f"{type(exc).__name__}: {exc}")
    return not check.failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument(
        "--include-writes",
        action="store_true",
        help="also create a demo return ticket and exercise the address-change flow",
    )
    args = parser.parse_args()

    checks = [
        Check("order", ["查询订单 1234567890 的状态"], ("订单", "已发货")),
        Check("logistics", ["订单 1234567890 到哪里了"], ("运单号", "SF1234567890")),
        Check("multiturn", ["帮我查一下订单状态", "订单号是 1234567890"], ("已发货",)),
        Check("policy", ["七天无理由退货需要什么条件？"], ("退货",)),
        Check("invoice", ["发票怎么开？"], ("发票",)),
        Check("warranty", ["AirPods Pro 2 保修多久？"], ("保修",)),
        Check("recommendation", ["推荐一款降噪耳机"], ("AirPods", "降噪")),
        Check(
            "chitchat",
            ["你好，今天心情不错，随便聊聊"],
            (),
            forbidden=(
                "don't have access to a knowledge base",
                "参考：",
                "没有查询到您的具体订单",
                "暂时无法给出针对性结论",
            ),
        ),
        Check(
            "return-create",
            ["我要申请退货，订单号 1234567892，原因是商品损坏", "退货原因是商品损坏"],
            ("工单号",),
            stop_when=("工单号",),
            write=True,
        ),
        Check(
            "address-wrong-phone",
            ["把订单 1234567893 的地址改为北京市朝阳区测试路 1 号，手机号 19999999999"],
            ("不一致",),
            write=True,
        ),
    ]

    passed = 0
    executed = 0
    with httpx.Client(timeout=httpx.Timeout(240.0, connect=10.0)) as client:
        for check in checks:
            if check.write and not args.include_writes:
                continue
            executed += 1
            if run_check(client, args.base_url.rstrip("/"), check):
                passed += 1
                print(f"PASS {check.name}")
            else:
                print(f"FAIL {check.name}: {'; '.join(check.failures)}")

    print(f"\nE2E result: {passed}/{executed} passed")
    return 0 if passed == executed else 1


if __name__ == "__main__":
    sys.exit(main())
