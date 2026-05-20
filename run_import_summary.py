"""
独立脚本：将指定的每日数据汇总表（排产计划）导入 Neo4j。
用法：python run_import_summary.py [文件路径]
若不传文件路径，则自动从 ESSmail 目录选最新汇总表。
"""
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

from neo4j import AsyncGraphDatabase
from openpyxl import load_workbook

# ── Neo4j 连接参数（与 api/nl_router.py 保持一致）─────────────────────────────
NEO4J_URI      = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER     = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "changeme")

STATE_FILE = Path(__file__).parent / "api" / "import_state.json"

_driver = None

def get_driver():
    global _driver
    if _driver is None:
        _driver = AsyncGraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    return _driver


async def run_cypher(cypher: str, params: dict = None):
    driver = get_driver()
    async with driver.session() as session:
        result = await session.run(cypher, params or {})
        return await result.data()


# ── 复用 excel_importer 中的解析/写入函数 ──────────────────────────────────────
# 把项目根路径加入 sys.path，以便 import
sys.path.insert(0, str(Path(__file__).parent))

# Monkey-patch run_cypher to use our standalone driver
import api.nl_router as _nl
_nl._driver = None  # 重置，避免 FastAPI lifespan 未初始化报错

async def _patched_run_cypher(cypher, params=None):
    return await run_cypher(cypher, params)

_nl.run_cypher = _patched_run_cypher  # type: ignore

from api.excel_importer import (
    discover_summary_file,
    parse_production_plan,
    upsert_daily_plan,
    WATCH_DIR,
)


async def main():
    # 确定目标文件
    if len(sys.argv) > 1:
        target = Path(sys.argv[1])
    else:
        target = discover_summary_file()

    if not target or not target.exists():
        print(f"[ERROR] 文件不存在: {target}")
        return

    print(f"[INFO] 导入文件: {target.name}")

    # 解析三个排产Sheet
    wb = load_workbook(target, read_only=True, data_only=True)
    plan_rows = []
    for sheet_name, line_name in [
        ("宝洁线生产计划", "宝洁线"),
        ("二线生产计划 ",  "二线"),
        ("裹膜生产计划",   "裹膜"),
    ]:
        if sheet_name in wb.sheetnames:
            rows = parse_production_plan(wb[sheet_name], line_name)
            print(f"  {sheet_name}: 解析 {len(rows)} 行")
            plan_rows.extend(rows)
        else:
            print(f"  [WARN] Sheet '{sheet_name}' 不存在，跳过")

    print(f"[INFO] 共解析排产行: {len(plan_rows)}")

    # 清空旧 DailyPlan 节点
    print("[INFO] 清空旧 DailyPlan 节点...")
    await run_cypher("MATCH (p:DailyPlan) DETACH DELETE p")

    # 写入新数据
    print("[INFO] 写入 DailyPlan 节点...")
    n_nodes = await upsert_daily_plan(plan_rows) if plan_rows else 0
    print(f"[INFO] 成功写入节点数: {n_nodes}")

    # 更新 import_state.json
    state = {}
    if STATE_FILE.exists():
        try:
            state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    sum_mtime = str(int(target.stat().st_mtime))
    state["_summary"] = {
        "last_mtime":       sum_mtime,
        "last_imported_at": datetime.now().isoformat(timespec="seconds"),
        "file_name":        target.name,
        "plan_rows":        len(plan_rows),
    }
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[INFO] import_state.json 已更新 → {target.name}")

    await get_driver().close()
    print("[DONE] 排产计划导入完成。")


if __name__ == "__main__":
    asyncio.run(main())
