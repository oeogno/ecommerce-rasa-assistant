"""命令行验证 GraphRAG 检索效果。

用法：
    .\\.venv-services\\Scripts\\python.exe scripts\\search_graph.py "七天无理由退货需要什么条件"
    .\\.venv-services\\Scripts\\python.exe scripts\\search_graph.py "订单 1234567890 的耳机保修吗" --top-k 5
    .\\.venv-services\\Scripts\\python.exe scripts\\search_graph.py "发票怎么开" --json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.graphrag.retriever import retrieve  # noqa: E402


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", nargs="+", help="用户问题")
    parser.add_argument("--top-k", type=int, default=5, help="返回的知识片段数量")
    parser.add_argument("--no-expand", action="store_true", help="关闭图扩展，仅比较向量检索")
    parser.add_argument("--context", action="store_true", help="只输出提供给 LLM 的上下文")
    parser.add_argument("--json", action="store_true", help="输出完整 JSON 结果")
    return parser.parse_args()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = _parse_args()
    query = " ".join(args.query)
    try:
        result = retrieve(query, top_k=args.top_k, expand=not args.no_expand)
    except Exception as exc:  # noqa: BLE001
        print(f"检索失败：{type(exc).__name__}: {exc}")
        print("请先运行 `scripts/init_neo4j.py`，并确认 Neo4j 正在运行。")
        return 1

    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
        return 0
    if args.context:
        print(result.context)
        return 0

    print(f"查询：{result.query}")
    print(f"识别实体：{json.dumps(result.entities, ensure_ascii=False)}")
    print(f"\n{result.context}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
