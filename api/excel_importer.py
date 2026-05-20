"""
Excel importer — parses vendor daily inventory .xlsx files from
the configured WATCH_DIR and merges into Neo4j.

Key rules
---------
* File-name carries date:  ...库存表YYYY.M.D.xlsx
* Multiple files per vendor → keep only the **latest dated** one
* Idempotent: MERGE by (Product.productCode), (Material.materialCode),
  (Batch.batchNo), (InventorySnapshot.snapshotId)
* Last-import state stored in `import_state.json` next to this file
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

WATCH_DIR     = Path(os.environ.get("WATCH_DIR", r"C:\PCCESS\ESSmail"))  # Power Automate 保存附件的目录
STATE_FILE    = Path(__file__).parent / "import_state.json" # 各供应商最近导入状态的持久化文件
DATE_IN_NAME  = re.compile(r"(\d{4})[.\-_](\d{1,2})[.\-_](\d{1,2})")  # 从文件名提取日期
VENDOR_PREFIX = re.compile(r"^(.+?)\s*[宝][洁]")  # 提取供应商名（宝洁之前的部分）


# ── 导入状态持久化 ───────────────────────────────────────────────────────────
def load_state() -> dict:
    """读取 import_state.json，返回各供应商的最近导入记录。"""
    if STATE_FILE.exists():
        try: return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception: return {}
    return {}


def save_state(state: dict) -> None:
    """将导入状态写回 import_state.json（UTF-8，格式化输出）。"""
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


# ── 文件发现与选择 ───────────────────────────────────────────────────────────
@dataclass
class XlsxFile:
    path: Path
    vendor: str
    file_date: date

    @property
    def key(self) -> str:
        return f"{self.vendor}|{self.file_date.isoformat()}"


def discover_files(watch_dir: Path = WATCH_DIR) -> list[XlsxFile]:
    """
    扫描目录，每个供应商只保留日期最新的文件。
    处理逻辑：
    - 跳过 ~$ 开头的临时文件（Excel 打开时的锁定副本）
    - 从文件名正则提取日期（支持 . - _ 分隔符）
    - 同一供应商同一日期有多个文件时，选较短文件名（即无 (2) 后缀的原始文件）
    """
    by_vendor: dict[str, XlsxFile] = {}
    for p in watch_dir.glob("*.xlsx"):
        if p.name.startswith("~$"):
            continue
        m = DATE_IN_NAME.search(p.name)
        if not m:
            continue
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        v_match = VENDOR_PREFIX.search(p.name)
        vendor = v_match.group(1).strip() if v_match else p.stem
        key = vendor
        existing = by_vendor.get(key)
        if (
            existing is None
            or d > existing.file_date
            or (d == existing.file_date and len(p.name) < len(existing.path.name))  # prefer non-(2)
        ):
            by_vendor[key] = XlsxFile(path=p, vendor=vendor, file_date=d)
    return list(by_vendor.values())

# 每日数据汇总表文件名模式（不含日期后缀的旧格式，或含日期后缀的新格式均可匹配）
SUMMARY_PATTERN = re.compile(r"宝洁每日数据汇总表")


def discover_summary_file(watch_dir: Path = WATCH_DIR) -> "Path | None":
    """查找每日数据汇总表文件（名称中含"宝洁每日数据汇总表"）。多个时取修改时间最新的。"""
    candidates = [
        p for p in watch_dir.glob("*.xlsx")
        if not p.name.startswith("~$") and SUMMARY_PATTERN.search(p.name)
    ]
    return max(candidates, key=lambda p: p.stat().st_mtime) if candidates else None


def _find_monthly_sheet(wb):
    """在工作簿中查找月份表（5月、6月…），按正则 r'^\\d+月$' 匹配。"""
    for name in wb.sheetnames:
        if re.match(r"^\d+月$", name.strip()):
            return wb[name]
    return None


@dataclass
class ShipmentPlanRow:
    product_code: str | None
    su_factor: float
    planned_qty_cs: float
    planned_msu: float   # planned_qty_cs / su_factor


def parse_shipment_plan(wb) -> list[ShipmentPlanRow]:
    """
    从库存文件月份表（5月/6月…）解析每行计划发货数据。
    T列(index=19)=计划发货量(箱)，C列(index=2)=SU factor。
    B列(index=1)=宝洁编码（productCode）。
    排除最后一行（合计行，T值为所有行最大值）。
    返回每 SKU 一条 ShipmentPlanRow 供写入 Neo4j。
    """
    ws = _find_monthly_sheet(wb)
    if ws is None:
        return []
    rows_raw: list[tuple] = []
    for row in ws.iter_rows(min_row=4, values_only=True):   # 跳过前3行表头
        t_val = row[19] if len(row) > 19 else None   # T列 计划发货量（箱）
        c_val = row[2]  if len(row) > 2  else None   # C列 SU factor
        b_val = row[1]  if len(row) > 1  else None   # B列 产品编码
        if (isinstance(t_val, (int, float)) and isinstance(c_val, (int, float))
                and float(c_val) != 0):
            rows_raw.append((b_val, float(t_val), float(c_val)))
    if not rows_raw:
        return []
    # 排除最后一行（合计行）
    data_rows = rows_raw[:-1]
    out = []
    for b_val, t, c in data_rows:
        out.append(ShipmentPlanRow(
            product_code=str(b_val) if b_val is not None else None,
            su_factor=c,
            planned_qty_cs=t,
            planned_msu=t / c,
        ))
    return out


def parse_production_plan(ws, line: str) -> list[DailyPlanRow]:
    """
    解析排产计划工作表（宝洁线/二线/裹膜生产计划），从第 6 行开始读取。
    列映射（0-indexed）：
    0=A=planTime(开始时间), 1=B=productCode, 2=C=productName/"CHANGE OVER",
    3=D=planQtyCS, 4=E=actualQtyCS, 10=K=productType, 11=L=planMSU, 12=M=actualMSU

    时间段逻辑：
    - 生产行：B列有编码，A列为该 SKU 生产任务开始时间
    - CHANGE OVER 行：B列为空，C列含"CHANGE OVER"，A列为转产开始时间
      → 同时作为上一个生产行的 end_time
    - remaining_msu = planMSU(L) - actualMSU(M)，即每日 08:00 报表导出时剩余待完成产量
    """
    out: list[DailyPlanRow] = []
    for row in ws.iter_rows(min_row=6, values_only=True):
        if not row or all(v is None for v in row[:13]):
            continue
        plan_time  = row[0]
        prod_code  = row[1]
        prod_name  = row[2]
        plan_cs    = row[3]
        actual_cs  = row[4]
        prod_type  = row[10] if len(row) > 10 else None
        plan_msu   = row[11] if len(row) > 11 else None
        actual_msu = row[12] if len(row) > 12 else None
        if plan_time is None:
            continue
        if isinstance(plan_time, date) and not isinstance(plan_time, datetime):
            plan_time = datetime.combine(plan_time, datetime.min.time())
        if not isinstance(plan_time, datetime):
            continue
        name_str = str(prod_name or "").lower()
        is_co = "change over" in name_str or "changeover" in name_str or "计划停机" in name_str
        out.append(DailyPlanRow(
            plan_time=plan_time,
            product_code=str(prod_code) if prod_code is not None else None,
            product_name=str(prod_name or "").strip(),
            plan_qty_cs=_to_float(plan_cs),
            actual_qty_cs=_to_float(actual_cs),
            plan_msu=_to_float(plan_msu),
            actual_msu=_to_float(actual_msu),
            product_type=str(prod_type).strip() if prod_type else None,
            is_change_over=is_co,
            line=line,
        ))

    # 二次扫描：为每个生产行填入 end_time（= 下一个 CHANGE OVER 行的 plan_time）
    # 并计算 remaining_msu = plan_msu - actual_msu（报表导出时剩余未完成产量）
    for i, row in enumerate(out):
        if row.is_change_over:
            continue
        # 向后找第一个 CHANGE OVER 行作为本任务的截止时间
        for j in range(i + 1, len(out)):
            if out[j].is_change_over:
                row.end_time = out[j].plan_time
                break
        row.remaining_msu = max(0.0, row.plan_msu - row.actual_msu)

    return out

# ── Excel 解析 ───────────────────────────────────────────────────────────────────
# FGRow 对应“成品”工作表一行，属性与 Excel 列一一对应（详见产品说明书 §2.3）
@dataclass
class FGRow:
    description: str
    uom: str
    productCode: str
    msuFactor: float
    materialCode: str
    batchNo: str
    qty: float
    e303Qty: float
    pendingQty: float
    msu: float
    releaseStatus: str
    productionDate: date | None
    expiryDate: date | None
    storageDays: float | None


# RMRow 对应“聂粒”工作表一行，属性与 Excel 列一一对应（详见产品说明书 §2.3）
@dataclass
class RMRow:
    stockStatus: str    # 在途库存/车间库存/仓库库存
    description: str
    uom: str
    pgCode: str
    materialCode: str
    batchNo: str
    qtyMT: float
    producibleBoxes: float
    productionDate: date | None
    expiryDate: date | None
    storageDays: float | None


# DailyPlanRow 对应排产计划工作表一行（宝洁线/二线/裹膜生产计划）
@dataclass
class DailyPlanRow:
    plan_time: datetime
    product_code: str | None
    product_name: str | None
    plan_qty_cs: float
    actual_qty_cs: float
    plan_msu: float
    actual_msu: float
    product_type: str | None   # '成品' '半品' or None
    is_change_over: bool
    line: str                  # '宝洁线' '二线' '裹膜'
    end_time: "datetime | None" = None   # 下一个 CHANGE OVER 行的开始时间（即本任务截止时间）
    remaining_msu: float = 0.0           # 截至报表导出时（每日 08:00）剩余待完成 MSU = plan_msu - actual_msu


def _to_date(v: Any) -> date | None:
    """将 Excel 单元格值转为 Python date（兼容 datetime / date / None）。"""
    if isinstance(v, datetime): return v.date()
    if isinstance(v, date):     return v
    return None


def _to_float(v: Any, default: float = 0.0) -> float:
    """将单元格值转为浮点数，处理 None、空字符串、#ERR Excel 错误值。"""
    try:
        if v is None or v == "" or (isinstance(v, str) and v.startswith("#")):
            return default
        return float(v)
    except (TypeError, ValueError):
        return default


def _is_summary(row_desc: Any) -> bool:
    """判断该行是否为汇总行（如《汇总》《合计》），是则跳过不导入。"""
    return isinstance(row_desc, str) and ("汇总" in row_desc or "合计" in row_desc)


def parse_fg(ws) -> list[FGRow]:
    """
    解析“成品”工作表，从第 3 行开始读取有效批次行。
    跳过条件：头部 2 行表头 / 汇总行 / 批次号或产品编码为空。
    D列（msuFactor）和 E列（materialCode）在 Excel 中为隐象列，
    openpyxl data_only=True 仍可读取。
    """
    out: list[FGRow] = []
    for row in ws.iter_rows(min_row=3, values_only=True):
        if not row or _is_summary(row[0]):
            continue
        desc, uom, prod_code, msu_factor, mat_code, batch_no, qty, e303, pending, msu, status, _, prod_dt, store_days, exp_dt, *_ = row + (None,) * 20
        if not batch_no or not prod_code:
            continue
        out.append(FGRow(
            description=str(desc or "").strip(),
            uom=str(uom or "BOX"),
            productCode=str(prod_code),
            msuFactor=_to_float(msu_factor),
            materialCode=str(mat_code or ""),
            batchNo=str(batch_no),
            qty=_to_float(qty),
            e303Qty=_to_float(e303),
            pendingQty=_to_float(pending),
            msu=_to_float(msu),
            releaseStatus=str(status or "未知"),
            productionDate=_to_date(prod_dt),
            expiryDate=_to_date(exp_dt),
            storageDays=_to_float(store_days, default=None) if store_days is not None else None,
        ))
    return out


def parse_rm(ws) -> list[RMRow]:
    """
    解析“聂粒”工作表，从第 3 行开始。
    A 列（库存状态）使用合并单元格，只有第一子行有值，后续行继承 last_status。
    跳过条件：汇总行 / 批次号为空。
    """
    out: list[RMRow] = []
    last_status = "仓库库存"
    for row in ws.iter_rows(min_row=3, values_only=True):
        if not row or _is_summary(row[1]):
            continue
        status, desc, uom, pg_code, mat_code, batch_no, qty_mt, boxes, prod_dt, store_days, exp_dt, *_ = row + (None,) * 12
        if status: last_status = str(status)
        if not batch_no:
            continue
        out.append(RMRow(
            stockStatus=last_status or "仓库库存",
            description=str(desc or "").strip(),
            uom=str(uom or "MT"),
            pgCode=str(pg_code or ""),
            materialCode=str(mat_code or ""),
            batchNo=str(batch_no),
            qtyMT=_to_float(qty_mt),
            producibleBoxes=_to_float(boxes),
            productionDate=_to_date(prod_dt),
            expiryDate=_to_date(exp_dt),
            storageDays=_to_float(store_days, default=None) if store_days is not None else None,
        ))
    return out


# ── Neo4j MERGE 写入 ─────────────────────────────────────────────────────────────────
async def upsert_fg(rows: list[FGRow], snapshot_date: date, vendor: str) -> int:
    """
    将成品行写入 Neo4j。
    Product 为主数据（MERGE 保留），Batch / InventorySnapshot 为运营数据（已由 wipe 清空，直接 CREATE）。
    """
    from api.nl_router import run_cypher
    from datetime import datetime
    import_ts = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")

    cy = """
UNWIND $rows AS r
MERGE (p:Product {productCode: r.productCode})
  ON CREATE SET p.name = r.description, p.uom = r.uom, p.msuFactor = r.msuFactor,
                p.materialCode = r.materialCode, p.activeFlag = true
  ON MATCH  SET p.name = r.description, p.msuFactor = r.msuFactor

CREATE (b:Batch {batchNo: r.batchNo})
  SET b.sourceType = 'FG', b.productionDate = date(r.productionDate),
      b.expiryDate = date(r.expiryDate), b.releaseStatus = r.releaseStatus,
      b.storageDays = r.storageDays

MERGE (b)-[:BELONGS_TO_PRODUCT]->(p)

CREATE (inv:InventorySnapshot {snapshotId: r.batchNo + '_' + $snap})
  SET inv.snapshotDate = date($snap), inv.qty = r.qty, inv.msu = r.msu,
      inv.e303Qty = r.e303Qty, inv.pendingQty = r.pendingQty,
      inv.stockStatus = r.releaseStatus, inv.sourceFile = $vendor,
      inv.importedAt = $ts
CREATE (inv)-[:FOR_BATCH]->(b)
RETURN count(*) AS n
"""
    payload = [{
        "description": r.description, "uom": r.uom, "productCode": r.productCode,
        "msuFactor": r.msuFactor, "materialCode": r.materialCode, "batchNo": r.batchNo,
        "qty": r.qty, "msu": r.msu, "e303Qty": r.e303Qty, "pendingQty": r.pendingQty,
        "releaseStatus": r.releaseStatus, "storageDays": r.storageDays,
        "productionDate": r.productionDate.isoformat() if r.productionDate else None,
        "expiryDate":     r.expiryDate.isoformat()     if r.expiryDate     else None,
    } for r in rows]
    res = await run_cypher(cy, {"rows": payload, "snap": snapshot_date.isoformat(), "vendor": vendor, "ts": import_ts})
    return res[0]["n"] if res else 0


async def upsert_rm(rows: list[RMRow], snapshot_date: date, vendor: str) -> int:
    """
    将皂粒行写入 Neo4j。
    Material 为主数据（MERGE 保留），Batch / InventorySnapshot 为运营数据（直接 CREATE）。
    """
    from api.nl_router import run_cypher
    from datetime import datetime
    import_ts = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")
    cy = """
UNWIND $rows AS r
MERGE (m:Material {materialCode: r.materialCode})
  ON CREATE SET m.name = r.description, m.uom = r.uom, m.materialType = 'RM',
                m.activeFlag = true
  ON MATCH  SET m.name = r.description

CREATE (b:Batch {batchNo: r.batchNo})
  SET b.sourceType = 'RM', b.productionDate = date(r.productionDate),
      b.expiryDate = date(r.expiryDate), b.storageDays = r.storageDays,
      b.qtyMT = r.qtyMT, b.producibleBoxes = r.producibleBoxes

MERGE (b)-[:BELONGS_TO_MATERIAL]->(m)

CREATE (inv:InventorySnapshot {snapshotId: r.batchNo + '_' + $snap})
  SET inv.snapshotDate = date($snap), inv.qty = r.qtyMT, inv.msu = 0.0,
      inv.stockStatus = r.stockStatus, inv.sourceFile = $vendor,
      inv.importedAt = $ts
CREATE (inv)-[:FOR_BATCH]->(b)
RETURN count(*) AS n
"""
    payload = [{
        "stockStatus": r.stockStatus, "description": r.description, "uom": r.uom,
        "materialCode": r.materialCode, "batchNo": r.batchNo,
        "qtyMT": r.qtyMT, "producibleBoxes": r.producibleBoxes,
        "storageDays": r.storageDays,
        "productionDate": r.productionDate.isoformat() if r.productionDate else None,
        "expiryDate":     r.expiryDate.isoformat()     if r.expiryDate     else None,
    } for r in rows]
    res = await run_cypher(cy, {"rows": payload, "snap": snapshot_date.isoformat(), "vendor": vendor, "ts": import_ts})
    return res[0]["n"] if res else 0


# ── 运营数据清空（每次导入前执行）──────────────────────────────────────────────────────
async def wipe_operational_data() -> None:
    """
    清空所有运营数据节点，保留主数据（本体层）。
    清空：Batch、InventorySnapshot、auto ExceptionCase、DailyPlan、WeeklyPlan
    保留：Product、Material、Rule、DDSMeeting、Decision、ActionItem 等主数据
    """
    from api.nl_router import run_cypher
    await run_cypher("MATCH (inv:InventorySnapshot) DETACH DELETE inv")
    await run_cypher("MATCH (b:Batch) DETACH DELETE b")
    await run_cypher("MATCH (exc:ExceptionCase {source: 'auto'}) DETACH DELETE exc")
    await run_cypher("MATCH (p:DailyPlan) DETACH DELETE p")
    await run_cypher("MATCH (p:WeeklyPlan) DETACH DELETE p")
    await run_cypher("MATCH (s:ShipmentPlan) DETACH DELETE s")


# ── 排产计划写入 Neo4j ─────────────────────────────────────────────────────────────
async def upsert_daily_plan(rows: list[DailyPlanRow]) -> int:
    """将排产计划行写入 Neo4j DailyPlan 节点，并与 Product 建立 PLANS_PRODUCT 关系。
    新增字段：
    - endTime: 下一个 CHANGE OVER 行的开始时间（本任务截止时间）
    - remainingMSU: 截至每日 08:00 报表导出时剩余未完成 MSU = planMSU - actualMSU
    """
    from api.nl_router import run_cypher
    payload = []
    for i, r in enumerate(rows):
        payload.append({
            "planId":        f"{r.line}-{i:04d}-{r.plan_time.strftime('%Y%m%dT%H%M%S')}",
            "planTime":      r.plan_time.strftime("%Y-%m-%dT%H:%M:%S"),
            "planDate":      r.plan_time.date().isoformat(),
            "endTime":       r.end_time.strftime("%Y-%m-%dT%H:%M:%S") if r.end_time else None,
            "productCode":   r.product_code,
            "productName":   r.product_name,
            "planQtyCS":     r.plan_qty_cs,
            "actualQtyCS":   r.actual_qty_cs,
            "planMSU":       r.plan_msu,
            "actualMSU":     r.actual_msu,
            "remainingMSU":  r.remaining_msu,
            "productType":   r.product_type,
            "isChangeOver":  r.is_change_over,
            "line":          r.line,
        })
    if not payload:
        return 0
    cy = """
UNWIND $rows AS r
CREATE (p:DailyPlan {
  planId: r.planId,
  planTime: datetime(r.planTime),
  planDate: date(r.planDate),
  endTime: CASE WHEN r.endTime IS NOT NULL THEN datetime(r.endTime) ELSE null END,
  productCode: r.productCode, productName: r.productName,
  planQtyCS: r.planQtyCS, actualQtyCS: r.actualQtyCS,
  planMSU: r.planMSU, actualMSU: r.actualMSU,
  remainingMSU: r.remainingMSU,
  productType: r.productType, isChangeOver: r.isChangeOver, line: r.line
})
WITH p, r
OPTIONAL MATCH (prod:Product {productCode: r.productCode})
FOREACH (_ IN CASE WHEN prod IS NOT NULL THEN [1] ELSE [] END |
  CREATE (p)-[:PLANS_PRODUCT]->(prod)
)
RETURN count(p) AS n
"""
    res = await run_cypher(cy, {"rows": payload})
    return res[0]["n"] if res else 0


async def upsert_shipment_plan(rows: list[ShipmentPlanRow], vendor: str) -> int:
    """将月份表计划发货数据写入 Neo4j ShipmentPlan 节点，并与 Product 建立关系。"""
    from api.nl_router import run_cypher
    if not rows:
        return 0
    payload = [{
        "planId":        f"SHIP-{vendor}-{i:04d}",
        "productCode":   r.product_code,
        "suFactor":      r.su_factor,
        "plannedQtyCS":  r.planned_qty_cs,
        "plannedMSU":    r.planned_msu,
        "vendor":        vendor,
    } for i, r in enumerate(rows)]
    cy = """
UNWIND $rows AS r
CREATE (s:ShipmentPlan {
  planId: r.planId, productCode: r.productCode,
  suFactor: r.suFactor, plannedQtyCS: r.plannedQtyCS,
  plannedMSU: r.plannedMSU, vendor: r.vendor
})
WITH s, r
OPTIONAL MATCH (p:Product {productCode: r.productCode})
FOREACH (_ IN CASE WHEN p IS NOT NULL THEN [1] ELSE [] END |
  CREATE (s)-[:SHIPS_PRODUCT]->(p)
)
RETURN count(s) AS n
"""
    res = await run_cypher(cy, {"rows": payload})
    return res[0]["n"] if res else 0


# ── 自动生成 ExceptionCase 节点 ───────────────────────────────────────────────────────
async def generate_exception_cases(snap_date: date) -> int:
    """
    根据当前快照自动生成 ExceptionCase 节点（每次已由 wipe 清空旧值），返回新建数量。
    规则：AGE-001（≥90天 Critical）/ AGE-002（61-89天 High）
          MSU-001（SKU总MSU≥115 High）/ FROZEN-001（冻结/破箱 Medium）
    """
    from api.nl_router import run_cypher
    from datetime import datetime
    snap = snap_date.isoformat()
    now_str = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")

    # 确保 Rule 节点存在（仅用 ruleCode 做 MERGE key，避免属性不同时产生重复节点）
    await run_cypher("""
MERGE (r1:Rule {ruleCode: 'AGE-001'})
  ON CREATE SET r1.name = '库龄超90天',    r1.category = 'AGE',    r1.threshold = 90
MERGE (r2:Rule {ruleCode: 'AGE-002'})
  ON CREATE SET r2.name = '库龄61-89天预警', r2.category = 'AGE',  r2.threshold = 61
MERGE (r3:Rule {ruleCode: 'MSU-001'})
  ON CREATE SET r3.name = 'SKU总MSU超115', r3.category = 'MSU',    r3.threshold = 115
MERGE (r4:Rule {ruleCode: 'FROZEN-001'})
  ON CREATE SET r4.name = '冻结/破箱批次',  r4.category = 'FROZEN', r4.threshold = 0
""")

    total = 0

    # Step 3a：AGE-001 — 库龄 ≥ 90 天（已排除冻结）
    r1 = await run_cypher("""
MATCH (r:Rule {ruleCode: 'AGE-001'}) WITH r ORDER BY id(r) LIMIT 1
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG'
  AND NOT b.releaseStatus IN ['Frozen','Blocked','Hold','Broken','冻结','冻结破箱','破箱']
WITH r, b, duration.inDays(b.productionDate, inv.snapshotDate).days + 1 AS ageDays
WHERE ageDays >= 90
CREATE (exc:ExceptionCase {
  exceptionId:   'AUTO-AGE001-' + b.batchNo,
  status:        'Open',
  severity:      'Critical',
  triggerReason: '批次 ' + b.batchNo + ' 库龄 ' + toString(ageDays) + ' 天，超90天红线',
  source:        'auto',
  createdAt:     datetime($now)
})
CREATE (exc)-[:TRIGGERED_BY]->(r)
CREATE (exc)-[:ABOUT]->(b)
RETURN count(exc) AS n
""", {"snap": snap, "now": now_str})
    total += r1[0]["n"] if r1 else 0

    # Step 3b：AGE-002 — 库龄 61–89 天（已排除冻结）
    r2 = await run_cypher("""
MATCH (r:Rule {ruleCode: 'AGE-002'}) WITH r ORDER BY id(r) LIMIT 1
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG'
  AND NOT b.releaseStatus IN ['Frozen','Blocked','Hold','Broken','冻结','冻结破箱','破箱']
WITH r, b, duration.inDays(b.productionDate, inv.snapshotDate).days + 1 AS ageDays
WHERE ageDays >= 61 AND ageDays < 90
CREATE (exc:ExceptionCase {
  exceptionId:   'AUTO-AGE002-' + b.batchNo,
  status:        'Open',
  severity:      'High',
  triggerReason: '批次 ' + b.batchNo + ' 库龄 ' + toString(ageDays) + ' 天，进入黄色预警区间（61-89天）',
  source:        'auto',
  createdAt:     datetime($now)
})
CREATE (exc)-[:TRIGGERED_BY]->(r)
CREATE (exc)-[:ABOUT]->(b)
RETURN count(exc) AS n
""", {"snap": snap, "now": now_str})
    total += r2[0]["n"] if r2 else 0

    # Step 3c：MSU-001 — 该产品总 MSU ≥ 115
    r3 = await run_cypher("""
MATCH (r:Rule {ruleCode: 'MSU-001'}) WITH r ORDER BY id(r) LIMIT 1
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG'
WITH r, p, sum(coalesce(inv.msu, 0)) AS totalMSU
WHERE totalMSU >= 115
CREATE (exc:ExceptionCase {
  exceptionId:   'AUTO-MSU001-' + p.productCode,
  status:        'Open',
  severity:      'High',
  triggerReason: p.name + ' 总MSU ' + toString(round(totalMSU, 1)) + '，超115阈值',
  source:        'auto',
  createdAt:     datetime($now)
})
CREATE (exc)-[:TRIGGERED_BY]->(r)
CREATE (exc)-[:ABOUT]->(p)
RETURN count(exc) AS n
""", {"snap": snap, "now": now_str})
    total += r3[0]["n"] if r3 else 0

    # Step 3d：FROZEN-001 — 当前快照中实际存在的冻结/破箱批次
    r4 = await run_cypher("""
MATCH (r:Rule {ruleCode: 'FROZEN-001'}) WITH r ORDER BY id(r) LIMIT 1
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap)
  AND b.releaseStatus IN ['Frozen','Blocked','Hold','Broken','冻结','冻结破箱','破箱']
WITH r, b, duration.inDays(b.productionDate, date($snap)).days + 1 AS ageDays
CREATE (exc:ExceptionCase {
  exceptionId:   'AUTO-FROZEN001-' + b.batchNo,
  status:        'Open',
  severity:      'Medium',
  triggerReason: '批次 ' + b.batchNo + ' 状态 [' + b.releaseStatus + ']，库龄 ' + toString(ageDays) + ' 天',
  source:        'auto',
  createdAt:     datetime($now)
})
CREATE (exc)-[:TRIGGERED_BY]->(r)
CREATE (exc)-[:ABOUT]->(b)
RETURN count(exc) AS n
""", {"snap": snap, "now": now_str})
    total += r4[0]["n"] if r4 else 0

    return total


# ── 130 MSU 爆仓预警计算 ────────────────────────────────────────────────────────────
async def compute_overflow_forecast() -> dict:
    """
    按当前排产计划逐行累加，计算是否会超过 130 MSU 爆仓阈值。

    公式：
    base = Σ(InventorySnapshot.msu) − 计划发货总MSU
    对最后一个有实际产量(actualMSU>0)的行：base = base − planMSU + actualMSU
    然后逐行（仅宝洁线成品，跳过 changeOver）累加 planMSU：
      首次 base > 130 时即为预警点。
    """
    from api.nl_router import run_cypher

    # 1. 当前成品库存总 MSU（仅 FG，排除皂粒快照）
    r1 = await run_cypher(
        "MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch {sourceType:'FG'}) "
        "RETURN sum(coalesce(inv.msu, 0)) AS totalMSU"
    )
    current_msu = float((r1[0]["totalMSU"] or 0) if r1 else 0)

    # 2. 计划发货总 MSU（从 Neo4j ShipmentPlan 节点读取）
    r_ship = await run_cypher(
        "MATCH (s:ShipmentPlan) RETURN sum(coalesce(s.plannedMSU, 0)) AS totalShipMSU"
    )
    planned_shipment_msu = float((r_ship[0]["totalShipMSU"] or 0) if r_ship else 0)
    base_msu = current_msu - planned_shipment_msu

    # 3. 宝洁线生产计划（全部行，按时间排序）
    r2 = await run_cypher("""
MATCH (p:DailyPlan)
WHERE p.line = '宝洁线'
RETURN p.planTime AS planTime, p.productCode AS productCode,
       p.productName AS productName, p.planMSU AS planMSU,
       p.actualMSU AS actualMSU, p.productType AS productType,
       p.isChangeOver AS isChangeOver
ORDER BY p.planTime ASC
""")
    if not r2:
        return {"overflow": False, "currentMSU": round(current_msu, 2),
                "plannedShipmentMSU": round(planned_shipment_msu, 2),
                "baseMSU": round(base_msu, 2), "projectedMSU": round(base_msu, 2),
                "message": None}

    # 4. 找最后一个有实际产量的行，用实际值替换计划值调整 base
    last_actual_idx = -1
    for i, row in enumerate(r2):
        if float(row.get("actualMSU") or 0) > 0:
            last_actual_idx = i
    if last_actual_idx >= 0:
        lr = r2[last_actual_idx]
        base_msu = base_msu - float(lr.get("planMSU") or 0) + float(lr.get("actualMSU") or 0)

    # 5. 逐行累加未来计划（仅成品，跳过 changeOver）
    running_msu = base_msu
    for row in r2[last_actual_idx + 1:]:
        if row.get("isChangeOver"):
            continue
        if row.get("productType") != "成品":
            continue
        plan_msu = float(row.get("planMSU") or 0)
        running_msu += plan_msu
        if running_msu > 130:
            pt = row.get("planTime")
            date_str = str(pt)[:10] if pt else "未知"
            pname = row.get("productName") or "未知产品"
            pcode = row.get("productCode") or ""
            return {
                "overflow": True,
                "currentMSU": round(current_msu, 2),
                "plannedShipmentMSU": round(planned_shipment_msu, 2),
                "baseMSU": round(current_msu - planned_shipment_msu, 2),
                "projectedMSU": round(running_msu, 2),
                "overflowAt": date_str,
                "productCode": pcode,
                "productName": pname,
                "planMSU": round(plan_msu, 2),
                "message": (f"按照当前排产计划，预计在 {date_str} 生产"
                            f" {pname}（{pcode}）{plan_msu:.2f} MSU 时爆仓，"
                            f"请确认是否需要调整计划"),
            }

    return {
        "overflow": False,
        "currentMSU": round(current_msu, 2),
        "plannedShipmentMSU": round(planned_shipment_msu, 2),
        "baseMSU": round(current_msu - planned_shipment_msu, 2),
        "projectedMSU": round(running_msu, 2),
        "message": None,
    }


# ── 顶层入口：扫描 + 导入 ───────────────────────────────────────────────────────────
async def scan_and_import(force: bool = False) -> dict:
    """
    扫描目录，将未处理的文件导入到 Neo4j。
    导入成功后自动调用 invalidate_snapshot_cache()，
    让下次 Copilot 查询自动使用新快照日期。
    force=True：忽略已导入记录，重新导入当前最新文件。
    返回 {imported, skipped, state, log, ran_at}。
    """
    log: list[dict] = []
    imported = 0
    skipped  = 0
    state    = load_state()

    # ── 第一步：分拣待导入文件 ─────────────────────────────────────────────────────
    all_files = discover_files()
    to_import: list[XlsxFile] = []
    for f in all_files:
        last = state.get(f.vendor, {}).get("last_imported_date")
        if not force and last == f.file_date.isoformat():
            log.append({"vendor": f.vendor, "file": f.path.name, "status": "skipped (already imported)"})
            skipped += 1
        else:
            to_import.append(f)

    # ── 第二步：预读所有文件（确认可访问），再清空运营数据，最后写入 ─────────────────
    if to_import:
        # 预读：先把所有 workbook 加载到内存，任何一个失败则中止，不执行 wipe
        preloaded: list[tuple] = []   # [(f, fg_rows, rm_rows, snap_date, ship_rows), ...]
        prefail = False
        for f in to_import:
            try:
                wb = load_workbook(f.path, read_only=True, data_only=True)
                fg_rows = parse_fg(wb["成品"]) if "成品" in wb.sheetnames else []
                rm_rows = parse_rm(wb["皂粒"]) if "皂粒" in wb.sheetnames else []
                snap_date = f.file_date + timedelta(days=1)
                ship_rows = parse_shipment_plan(wb)   # 逐行解析计划发货，写入 Neo4j
                preloaded.append((f, fg_rows, rm_rows, snap_date, ship_rows))
            except Exception as exc:
                log.append({"vendor": f.vendor, "file": f.path.name, "status": f"FAILED (pre-read): {exc}"})
                prefail = True

        if prefail:
            log.append({"status": "ABORTED: 预读失败，已跳过 wipe，数据库未修改"})
        else:
            # 全部预读成功，安全执行 wipe（ShipmentPlan 也在 wipe 范围内）
            await wipe_operational_data()
            for f, fg_rows, rm_rows, snap_date, ship_rows in preloaded:
                try:
                    n_fg   = await upsert_fg(fg_rows, snap_date, f.vendor) if fg_rows else 0
                    n_rm   = await upsert_rm(rm_rows, snap_date, f.vendor) if rm_rows else 0
                    n_ship = await upsert_shipment_plan(ship_rows, f.vendor) if ship_rows else 0
                    ship_msu = sum(r.planned_msu for r in ship_rows)
                    state[f.vendor] = {
                        "last_imported_date": f.file_date.isoformat(),
                        "last_imported_at":   datetime.now().isoformat(timespec="seconds"),
                        "file_name": f.path.name,
                        "fg_rows": len(fg_rows), "rm_rows": len(rm_rows),
                        "shipment_plan_rows": n_ship,
                        "planned_shipment_msu": round(ship_msu, 4),
                    }
                    log.append({"vendor": f.vendor, "file": f.path.name,
                                "fg": len(fg_rows), "rm": len(rm_rows),
                                "shipment_plan_nodes": n_ship,
                                "planned_shipment_msu": round(ship_msu, 4),
                                "status": "imported"})
                    imported += 1
                except Exception as exc:
                    log.append({"vendor": f.vendor, "file": f.path.name, "status": f"FAILED: {exc}"})

    # ── 第三步（新）：处理每日数据汇总表（排产计划）────────────────────────────────
    summary_path = discover_summary_file()
    if summary_path:
        sum_key = "_summary"
        sum_mtime = str(int(summary_path.stat().st_mtime))
        sum_last  = state.get(sum_key, {}).get("last_mtime")
        if force or sum_mtime != sum_last:
            try:
                swb = load_workbook(summary_path, read_only=True, data_only=True)
                plan_rows: list[DailyPlanRow] = []
                for sheet_name, line_name in [
                    ("宝洁线生产计划", "宝洁线"),
                    ("二线生产计划 ",  "二线"),
                    ("裹膜生产计划",   "裹膜"),
                ]:
                    if sheet_name in swb.sheetnames:
                        plan_rows.extend(parse_production_plan(swb[sheet_name], line_name))
                # 清空旧 DailyPlan（wipe 已清，但若仅汇总表更新时需单独清）
                from api.nl_router import run_cypher as _rc
                await _rc("MATCH (p:DailyPlan) DETACH DELETE p")
                n_plans = await upsert_daily_plan(plan_rows) if plan_rows else 0
                state[sum_key] = {
                    "last_mtime":       sum_mtime,
                    "last_imported_at": datetime.now().isoformat(timespec="seconds"),
                    "file_name":        summary_path.name,
                    "plan_rows":        len(plan_rows),
                }
                log.append({"file": summary_path.name, "plans": len(plan_rows),
                            "n_nodes": n_plans, "status": "imported"})
            except Exception as exc:
                log.append({"file": str(summary_path.name), "status": f"FAILED: {exc}"})

    save_state(state)
    exc_count = 0
    if imported > 0:
        from api.nl_router import invalidate_snapshot_cache
        invalidate_snapshot_cache()
        try:
            latest_snap = max(
                (date.fromisoformat(v["last_imported_date"]) + timedelta(days=1)
                 for v in state.values() if isinstance(v, dict) and "last_imported_date" in v),
                default=None,
            )
            if latest_snap:
                exc_count = await generate_exception_cases(latest_snap)
        except Exception as exc_err:
            log.append({"status": f"ExceptionCase generation FAILED: {exc_err}"})

    # ── 第三步：校验当天文件是否已加载 ───────────────────────────────────────────────
    # 快照日期 = 文件日期 + 1，今天的正确快照日期 = 今日
    today_snap = date.today().isoformat()
    current_snap = max(
        (date.fromisoformat(v["last_imported_date"]) + timedelta(days=1)
         for v in state.values() if isinstance(v, dict) and "last_imported_date" in v),
        default=None,
    )
    snap_ok = current_snap is not None and current_snap.isoformat() == today_snap
    snap_warning = None if snap_ok else (
        f"当前快照 {current_snap} 不是今日（{today_snap}），请确认已收到最新库存表并触发导入。"
        if current_snap else "尚无快照，请导入库存表。"
    )

    return {
        "imported": imported, "skipped": skipped, "exceptions_generated": exc_count,
        "snap_date": current_snap.isoformat() if current_snap else None,
        "snap_current": snap_ok,
        "snap_warning": snap_warning,
        "state": state, "log": log,
        "ran_at": datetime.now().isoformat(timespec="seconds"),
    }
