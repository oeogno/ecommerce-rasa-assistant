"""Smoke-test MySQL and Neo4j connections using values from .env."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pymysql
from dotenv import load_dotenv
from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def check_mysql() -> None:
    conn = pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3307")),
        user=os.getenv("MYSQL_USER", ""),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DATABASE", ""),
        connect_timeout=5,
        charset="utf8mb4",
    )
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT VERSION(), DATABASE()")
            version, database = cursor.fetchone()
            cursor.execute("SHOW TABLES")
            tables = [row[0] for row in cursor.fetchall()]
        print(f"MySQL OK | version={version} | database={database} | tables={len(tables)}")
        if tables:
            print(f"MySQL tables: {', '.join(tables)}")
    finally:
        conn.close()


def check_neo4j() -> None:
    driver = GraphDatabase.driver(
        os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687"),
        auth=(os.getenv("NEO4J_USER", "neo4j"), os.getenv("NEO4J_PASSWORD", "")),
    )
    try:
        driver.verify_connectivity()
        with driver.session() as session:
            version = session.run(
                "CALL dbms.components() YIELD name, versions, edition "
                "RETURN name, versions[0] AS version, edition"
            ).single()
            nodes = session.run("MATCH (n) RETURN count(n) AS count").single()["count"]
        print(
            f"Neo4j OK | {version['name']} {version['version']} ({version['edition']}) "
            f"| nodes={nodes}"
        )
    finally:
        driver.close()


def main() -> int:
    failed = False
    for name, check in (("MySQL", check_mysql), ("Neo4j", check_neo4j)):
        try:
            check()
        except Exception as exc:  # noqa: BLE001
            print(f"{name} FAILED | {type(exc).__name__}: {exc}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
