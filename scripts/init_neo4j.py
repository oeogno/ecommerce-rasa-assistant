"""初始化 Neo4j GraphRAG：约束、索引、业务图、政策知识图和 BGE 向量。

用法：
    .\\.venv-services\\Scripts\\python.exe scripts\\init_neo4j.py
    .\\.venv-services\\Scripts\\python.exe scripts\\init_neo4j.py --reset

默认模式可重复执行：业务实体使用 MERGE，知识节点会先清理再重建。
--reset 会删除 Neo4j 中的全部节点和关系（仅用于开发环境）。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.graphrag.ingest import build_graph  # noqa: E402


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reset",
        action="store_true",
        help="清空 Neo4j 后重新导入全部业务数据和知识库（仅用于开发环境）",
    )
    parser.add_argument(
        "--skip-embeddings",
        action="store_true",
        help="跳过 BGE 编码，仅验证图谱结构；此模式不能用于向量检索",
    )
    return parser.parse_args()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = _parse_args()
    try:
        stats = build_graph(reset=args.reset, skip_embeddings=args.skip_embeddings)
    except Exception as exc:  # noqa: BLE001
        print(f"GraphRAG 构建失败：{type(exc).__name__}: {exc}")
        print("请确认 `docker compose ps` 中 MySQL/Neo4j 均为 healthy，并检查 .env 配置。")
        return 1

    print("GraphRAG 构建完成。")
    print(f"  知识文档：{stats.documents} 个")
    print(f"  知识片段：{stats.chunks} 个（已写入 BGE 向量）")
    print(f"  总耗时：{stats.elapsed_seconds:.1f} 秒")
    print("\n节点数量：")
    for row in stats.nodes:
        print(f"  {row['label']:<24} {row['count']:>4}")
    print("\n关系数量：")
    for row in stats.relationships:
        print(f"  {row['type']:<24} {row['count']:>4}")
    print("\n索引状态：")
    for row in stats.indexes:
        print(f"  {row['name']:<34} {row.get('type', ''):<10} {row.get('state', '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
