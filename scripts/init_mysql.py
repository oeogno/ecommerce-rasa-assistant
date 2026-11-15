"""初始化电商示例库的 MySQL 表结构与种子数据。

用法：
    .\\.venv-services\\Scripts\\python.exe scripts\\init_mysql.py
    .\\.venv-services\\Scripts\\python.exe scripts\\init_mysql.py --reset

不带 --reset 时脚本只创建缺失的表，并跳过已存在的种子记录；
--reset 会先删除本项目创建的业务表，再重新建表和写入种子数据。
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Iterator

import pymysql
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = ROOT / "db" / "mysql"

# 删除时按依赖关系倒序执行。
TABLES = [
    "customers",
    "products",
    "orders",
    "order_items",
    "shipments",
    "shipment_events",
    "after_sales_tickets",
    "order_status_history",
]


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reset",
        action="store_true",
        help="删除业务表后重新建表并写入种子数据（仅用于开发环境）",
    )
    return parser.parse_args()


def _connect() -> pymysql.connections.Connection:
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3307")),
        user=os.getenv("MYSQL_USER", ""),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DATABASE", "ecommerce_cs"),
        charset="utf8mb4",
        autocommit=True,
        connect_timeout=10,
    )


def _statements(path: Path) -> Iterator[str]:
    """读取 SQL 文件并按分号拆分。

    当前 schema/seed 不包含存储过程、触发器或字符串内分号，
    因此按分号拆分即可；同时忽略整行 `--` 注释。
    """
    sql = "\n".join(
        line for line in path.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("--")
    )
    for raw in sql.split(";"):
        statement = raw.strip()
        if statement:
            yield statement


def _drop_tables(cursor: pymysql.cursors.Cursor) -> None:
    cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
    try:
        for table in reversed(TABLES):
            cursor.execute(f"DROP TABLE IF EXISTS `{table}`")
    finally:
        cursor.execute("SET FOREIGN_KEY_CHECKS = 1")
    print("已删除现有业务表。")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    args = _parse_args()
    load_dotenv(ROOT / ".env")

    sql_files = sorted(SQL_DIR.glob("*.sql"))
    if not sql_files:
        print(f"未找到 SQL 文件：{SQL_DIR}")
        return 1

    try:
        connection = _connect()
    except pymysql.err.OperationalError as exc:
        print(f"MySQL 连接失败：{exc}")
        print("请先运行 `docker compose up -d mysql`，并检查 .env 中的 MySQL 配置。")
        return 1

    try:
        with connection.cursor() as cursor:
            if args.reset:
                _drop_tables(cursor)

            for path in sql_files:
                print(f"执行 {path.relative_to(ROOT)} ...")
                for statement in _statements(path):
                    cursor.execute(statement)

            cursor.execute("SHOW TABLES")
            tables = sorted(row[0] for row in cursor.fetchall())
            print("\n当前业务表及行数：")
            for table in tables:
                cursor.execute(f"SELECT COUNT(*) FROM `{table}`")
                count = cursor.fetchone()[0]
                print(f"  {table:<24} {count:>4} 行")
    except pymysql.MySQLError as exc:
        print(f"初始化失败：{exc}")
        return 1
    finally:
        connection.close()

    print("\nMySQL 初始化完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
