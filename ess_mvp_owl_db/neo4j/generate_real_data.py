"""
ESS MVP – Real Data Cypher Generator
Reads all Input/*.xlsx files and writes real_data.cypher aligned with
ess_mvp_ontology.owl and schema.cypher.

Run:
  python generate_real_data.py
Output:
  ess_mvp_owl_db/neo4j/real_data.cypher
"""

import openpyxl
import msoffcrypto
import io
from datetime import date, timedelta, datetime
from pathlib import Path

# ──────────────────────────────────────────────
# Paths
# ──────────────────────────────────────────────
BASE     = Path(os.environ.get("PCCESS_ROOT", r"C:\PCCESS"))
INPUT    = BASE / "Input"
OUT_FILE = BASE / "ess_mvp_owl_db" / "neo4j" / "real_data.cypher"

F_INVENTORY = INPUT / "Vendor_Inventory_Report.xlsx"
F_AGING     = INPUT / "Monthly_Material_Aging_Report.xlsx"
F_DAILY     = INPUT / "Monthly_Daily_Summary.xlsx"
PASSWORD    = os.environ.get("EXCEL_PASSWORD", "changeme")

SNAPSHOT_DATE = date(2026, 4, 14)   # data-as-of date for the inventory file

# ──────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────

def open_wb(path, password=None):
    if password:
        try:
            with open(path, "rb") as f:
                office = msoffcrypto.OfficeFile(f)
                office.load_key(password=password)
                dec = io.BytesIO()
                office.decrypt(dec)
                dec.seek(0)
            return openpyxl.load_workbook(dec, read_only=True, data_only=True)
        except Exception:
            pass
    return openpyxl.load_workbook(path, read_only=True, data_only=True)


def safe(v):
    """Escape a string value for Cypher single-quote context."""
    if v is None:
        return ""
    s = str(v).strip().replace("'", "\\'").replace("\n", " ")
    return s


def cy_str(v):
    return f"'{safe(v)}'"


def cy_date(d):
    if isinstance(d, (date, datetime)):
        return f"date('{d.strftime('%Y-%m-%d')}')"
    if isinstance(d, str) and len(d) >= 10:
        return f"date('{d[:10]}')"
    return "null"


def cy_dt(d):
    if isinstance(d, datetime):
        return f"datetime('{d.strftime('%Y-%m-%dT%H:%M:%S')}')"
    return f"datetime('{safe(d)}')"


def batch_prod_date(batch_no: str) -> date | None:
    """
    Infer production date from PCC batch number.
    Format: 6DDD... where DDD is 3-digit day-of-year (2026).
    """
    try:
        doy = int(str(batch_no)[1:4])
        return date(2026, 1, 1) + timedelta(days=doy - 1)
    except Exception:
        return None


def storage_days(prod_dt: date | None, as_of: date = SNAPSHOT_DATE) -> int | None:
    if prod_dt:
        return (as_of - prod_dt).days
    return None


def risk_level(days: int | None) -> str:
    if days is None:
        return "Unknown"
    if days >= 90:
        return "Critical"
    if days >= 61:
        return "High"
    return "Low"


# ──────────────────────────────────────────────
# Collect data from Excel files
# ──────────────────────────────────────────────

print("Reading 成品 sheet …")
wb_inv = open_wb(F_INVENTORY)
ws_fg = wb_inv["成品"]
ws_soap = wb_inv["皂粒"]

# FG products and batches  (skip summary rows: empty productCode)
fg_products = {}   # productCode -> {name, msuFactor, materialCode, uom}
fg_batches  = []   # list of dicts per batch row

for row in ws_fg.iter_rows(min_row=3, values_only=True):
    desc, uom, pg_code, msu_factor, mat_code, batch_no, qty, e303_qty, pending_qty, msu_val, remark, _ = (list(row) + [None]*12)[:12]
    if not pg_code or not batch_no:
        continue
    pg_code   = str(pg_code).strip()
    batch_no  = str(batch_no).strip()
    msu_factor_f = float(msu_factor) if msu_factor else None
    qty_i     = int(float(qty)) if qty not in (None, "") else 0
    e303_i    = int(float(e303_qty)) if e303_qty not in (None, "") else 0
    pending_i = int(float(pending_qty)) if pending_qty not in (None, "") else 0
    msu_f     = float(msu_val) if msu_val not in (None, "") else 0.0
    remark_s  = str(remark).strip() if remark else ""
    release_status = "Frozen" if "冻结" in remark_s else "Released" if "放行" in remark_s else "PendingRelease"

    if pg_code not in fg_products:
        fg_products[pg_code] = {
            "name": safe(desc),
            "msuFactor": msu_factor_f,
            "materialCode": str(mat_code).strip() if mat_code else "",
            "uom": "BOX",
            "category": "FG",
        }

    pd = batch_prod_date(batch_no)
    sd = storage_days(pd)
    expiry_d = (pd + timedelta(days=90)) if pd else None

    fg_batches.append({
        "batchNo": batch_no,
        "productCode": pg_code,
        "productionDate": pd,
        "expiryDate": expiry_d,
        "storageDays": sd,
        "qty": qty_i,
        "e303Qty": e303_i,
        "pendingQty": pending_i,
        "msu": msu_f,
        "releaseStatus": release_status,
        "remark": remark_s,
    })

wb_inv.close()

print(f"  {len(fg_products)} unique products, {len(fg_batches)} FG batches")

# ── Soap noodles (raw material batches from 皂粒 sheet) ──
print("Reading 皂粒 sheet …")
wb_inv2 = open_wb(F_INVENTORY)
ws_soap2 = wb_inv2["皂粒"]

soap_batches = []
for row in ws_soap2.iter_rows(min_row=3, values_only=True):
    cells = list(row) + [None]*11
    location, desc, uom_s, pg_code, mat_code, batch_no, qty_mt, prod_boxes, prod_date_raw, stor_days_raw, use_by_raw = cells[:11]
    if not batch_no or str(batch_no).strip() in ("", "汇总", "0"):
        continue
    if "汇总" in str(desc or ""):
        continue
    pg_code_s = str(pg_code).strip() if pg_code else ""
    batch_s   = str(batch_no).strip()
    qty_f     = float(qty_mt) if qty_mt not in (None, "") else 0.0
    boxes_f   = float(prod_boxes) if prod_boxes not in (None, "") else 0.0
    prod_date = prod_date_raw.date() if isinstance(prod_date_raw, datetime) else (prod_date_raw if isinstance(prod_date_raw, date) else None)
    use_by    = use_by_raw.date() if isinstance(use_by_raw, datetime) else (use_by_raw if isinstance(use_by_raw, date) else None)
    stor_d    = float(stor_days_raw) if stor_days_raw not in (None, "") else None
    loc_s     = str(location).strip() if location else ""

    soap_batches.append({
        "materialCode": pg_code_s,
        "batchNo": batch_s,
        "location": loc_s,
        "qtyMT": qty_f,
        "producibleBoxes": boxes_f,
        "productionDate": prod_date,
        "storageDays": stor_d,
        "useByDate": use_by,
    })

wb_inv2.close()
print(f"  {len(soap_batches)} soap noodle batches")

# ── RM/PM materials from 物料库龄 sheet ──
print("Reading 物料库龄 2026年4月宝洁 sheet …")
wb_aging = open_wb(F_AGING, password=PASSWORD)
ws_aging = wb_aging["2026年4月宝洁"]

rm_materials = {}   # batchKey -> dict
rm_batches   = []

for row in ws_aging.iter_rows(min_row=9, values_only=True):
    cells = list(row) + [None]*22
    (mat_name, pg_code, spec, uom_s, prod_batch, supplier,
     wh_batch, wh_date_raw, prod_date_raw,
     prev_stock, monthly_arrival, wh_qty, workshop_qty,
     shelf_life_days, expiry_date_raw, warning_flag,
     msu_vol, confirm_flag) = cells[:18]

    if not pg_code or not wh_batch:
        continue
    pg_code_s = str(pg_code).strip()
    wh_batch_s = str(wh_batch).strip()
    mat_name_s = safe(mat_name)
    spec_s     = safe(spec)
    uom_ss     = str(uom_s).strip() if uom_s else "KG"
    wh_qty_f   = float(wh_qty) if wh_qty not in (None, "") else 0.0
    ws_qty_f   = float(workshop_qty) if workshop_qty not in (None, "") else 0.0
    total_qty  = wh_qty_f + ws_qty_f
    try:
        shelf_days = int(float(shelf_life_days)) if shelf_life_days not in (None, "", "N/A") else None
    except (ValueError, TypeError):
        shelf_days = None
    wh_date    = wh_date_raw.date() if isinstance(wh_date_raw, datetime) else (wh_date_raw if isinstance(wh_date_raw, date) else None)
    prod_date  = prod_date_raw.date() if isinstance(prod_date_raw, datetime) else (prod_date_raw if isinstance(prod_date_raw, date) else None)
    expiry_d   = expiry_date_raw.date() if isinstance(expiry_date_raw, datetime) else (expiry_date_raw if isinstance(expiry_date_raw, date) else None)
    warn_s     = str(warning_flag).strip() if warning_flag else "No"

    if pg_code_s not in rm_materials:
        rm_materials[pg_code_s] = {
            "name": mat_name_s,
            "materialCode": pg_code_s,
            "spec": spec_s,
            "uom": uom_ss,
            "shelfLifeDays": shelf_days,
            "materialType": "RM",
        }
    elif shelf_days and not rm_materials[pg_code_s].get("shelfLifeDays"):
        rm_materials[pg_code_s]["shelfLifeDays"] = shelf_days

    rm_batches.append({
        "batchNo": wh_batch_s,
        "materialCode": pg_code_s,
        "productionDate": prod_date,
        "receiveDate": wh_date,
        "expiryDate": expiry_d,
        "warehouseQty": wh_qty_f,
        "workshopQty": ws_qty_f,
        "totalQty": total_qty,
        "warning": warn_s,
        "releaseStatus": "Warning" if warn_s == "Yes" else "Available",
    })

wb_aging.close()
print(f"  {len(rm_materials)} RM materials, {len(rm_batches)} RM batches")

# ── Production records from 宝洁线生产计划 (April 2026 only) ──
print("Reading 宝洁线生产计划 (2026-04 only) …")
wb_daily = open_wb(F_DAILY)
ws_plan  = wb_daily["宝洁线生产计划"]

prod_records = []
for row in ws_plan.iter_rows(min_row=6, values_only=True):
    cells = list(row) + [None]*14
    dt_raw, pg_code, prod_name, plan_qty, actual_qty, hourly_rate, hours, ops, aux, total_ppl, prod_type, plan_msu, actual_msu = cells[:13]
    if not pg_code or not dt_raw:
        continue
    if not isinstance(dt_raw, datetime):
        continue
    if dt_raw.year != 2026 or dt_raw.month != 4:
        continue
    pg_code_s = str(pg_code).strip()
    plan_qty_i   = int(float(plan_qty)) if plan_qty not in (None, "") else 0
    actual_qty_i = int(float(actual_qty)) if actual_qty not in (None, "") else 0
    plan_msu_f   = float(plan_msu) if plan_msu not in (None, "") else 0.0
    actual_msu_f = float(actual_msu) if actual_msu not in (None, "") else 0.0
    prod_records.append({
        "datetime": dt_raw,
        "productCode": pg_code_s,
        "productName": safe(prod_name),
        "planQty": plan_qty_i,
        "actualQty": actual_qty_i,
        "planMSU": plan_msu_f,
        "actualMSU": actual_msu_f,
    })

wb_daily.close()
print(f"  {len(prod_records)} April 2026 production records")


# ──────────────────────────────────────────────
# Generate Cypher
# ──────────────────────────────────────────────
lines = []

def L(s=""):
    lines.append(s)

L("// ============================================================")
L("// PCC ESS MVP – Real Simulation Data")
L(f"// Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
L("// Source files: Input/*.xlsx (snapshot date 2026-04-14)")
L("// Run schema.cypher first, then run this file.")
L("// ============================================================")
L()

# ── Infrastructure ──
L("// ── Infrastructure ──────────────────────────────────────────")
L("MERGE (plant:Plant {plantCode: 'DG'})")
L("  SET plant.name = 'Sample Vendor Co., Ltd.',")
L("      plant.nameEn = 'Wilmar Oleochemicals (Dongguan) Co.';")
L()
L("MERGE (wh_fg:Warehouse {warehouseCode: 'WH-FG-DG'})")
L("  SET wh_fg.name = '东莞成品仓库', wh_fg.type = 'FG';")
L()
L("MERGE (wh_rm:Warehouse {warehouseCode: 'WH-RM-DG'})")
L("  SET wh_rm.name = '东莞原料仓库', wh_rm.type = 'RM';")
L()
L("MERGE (wh_ws:Warehouse {warehouseCode: 'WH-WS-DG'})")
L("  SET wh_ws.name = '东莞车间暂存区', wh_ws.type = 'WS';")
L()
L("MERGE (line5:ProductionLine {lineCode: 'LINE-05'})")
L("  SET line5.name = '宝洁生产线5号', line5.plantCode = 'DG';")
L()

# ── Source Files ──
L("// ── Source Files ─────────────────────────────────────────────")
src_files = [
    ("SRC-FG-INV-2026-04-14",   F_INVENTORY.name, "2026-04-14", "V20260414"),
    ("SRC-RM-AGING-2026-04",    F_AGING.name,     "2026-04-06", "V20260406"),
    ("SRC-DAILY-SUMMARY-APR26", F_DAILY.name,     "2026-04-15", "V20260415"),
]
for sfid, fname, recv, ver in src_files:
    L(f"MERGE (src:SourceFile {{sourceFileId: {cy_str(sfid)}}})")
    L(f"  SET src.fileName = {cy_str(fname)},")
    L(f"      src.fileType = 'xlsx',")
    L(f"      src.sourceChannel = 'email',")
    L(f"      src.receivedAt = datetime('{recv}T08:00:00'),")
    L(f"      src.versionId = {cy_str(ver)};")
    L()

# ── Rules ──
L("// ── Rules ───────────────────────────────────────────────────")
rules = [
    ("FG_90D_SHELF_LIFE",    "FG成品库龄90天上限",   "ShelfLife",  "High"),
    ("FG_60D_YELLOW_WARN",   "FG成品库龄61-89天黄色预警", "ShelfLife", "Medium"),
    ("FG_FREEZE_STATUS",     "FG批次冻结状态异常",   "ReleaseStatus", "High"),
    ("RM_EXPIRY_WARN",       "原材料效期不足90天警告", "ShelfLife", "High"),
    ("RM_CONSTRAINT_BLOCK",  "原材料负向约束触发阻断", "Constraint", "Critical"),
    ("FG_DAILY_INV_VERIFY",  "日结库存口径校验",      "Integrity",  "Medium"),
]
for rc, rn, rcat, sev in rules:
    L(f"MERGE (r:Rule {{ruleCode: {cy_str(rc)}}})")
    L(f"  SET r.ruleName = {cy_str(rn)},")
    L(f"      r.ruleCategory = {cy_str(rcat)},")
    L(f"      r.phaseEnabledFrom = 'MVP',")
    L(f"      r.severityDefault = {cy_str(sev)};")
    L()

# ── FG Products ──
L("// ── FG Products ──────────────────────────────────────────────")
for pcode, pdata in fg_products.items():
    nid = f"Product_{pcode}"
    L(f"MERGE (p:Product {{productCode: {cy_str(pcode)}}})")
    L(f"  SET p.name = {cy_str(pdata['name'])},")
    L(f"      p.msuFactor = {pdata['msuFactor'] or 0.0},")
    L(f"      p.materialCode = {cy_str(pdata['materialCode'])},")
    L(f"      p.uom = 'BOX',")
    L(f"      p.category = 'FG',")
    L(f"      p.activeFlag = true;")
    L()

# ── FG Batches + InventorySnapshots + Relationships ──
L("// ── FG Batches & InventorySnapshots ─────────────────────────")
seen_fg_batches = set()
for b in fg_batches:
    bno = b["batchNo"]
    if bno in seen_fg_batches:
        continue
    seen_fg_batches.add(bno)

    pd_cy  = cy_date(b["productionDate"]) if b["productionDate"] else "null"
    exp_cy = cy_date(b["expiryDate"])     if b["expiryDate"]     else "null"
    sd     = b["storageDays"] or "null"

    L(f"MERGE (b:Batch {{batchNo: {cy_str(bno)}}})")
    L(f"  SET b.productionDate = {pd_cy},")
    L(f"      b.expiryDate = {exp_cy},")
    L(f"      b.storageDays = {sd},")
    L(f"      b.releaseStatus = {cy_str(b['releaseStatus'])},")
    L(f"      b.sourceType = 'FG';")

    # Relationship: batch -> product
    L(f"WITH b")
    L(f"MATCH (p:Product {{productCode: {cy_str(b['productCode'])}}}) ")
    L(f"MERGE (b)-[:BELONGS_TO_PRODUCT]->(p);")
    L()

    # InventorySnapshot
    snap_id = f"INV-{SNAPSHOT_DATE}-{bno}"
    L(f"MERGE (inv:InventorySnapshot {{snapshotId: {cy_str(snap_id)}}})")
    L(f"  SET inv.snapshotDate = {cy_date(SNAPSHOT_DATE)},")
    L(f"      inv.qty = {b['qty']},")
    L(f"      inv.msu = {round(b['msu'], 6)},")
    L(f"      inv.e303Qty = {b['e303Qty']},")
    L(f"      inv.pendingQty = {b['pendingQty']},")
    L(f"      inv.stockStatus = {cy_str('Frozen' if b['releaseStatus'] == 'Frozen' else 'Available')};")
    L(f"WITH inv")
    L(f"MATCH (b:Batch {{batchNo: {cy_str(bno)}}})")
    L(f"MERGE (inv)-[:FOR_BATCH]->(b);")
    L(f"WITH inv")
    L(f"MATCH (wh:Warehouse {{warehouseCode: 'WH-FG-DG'}})")
    L(f"MERGE (inv)-[:AT_LOCATION]->(wh);")
    L()

# ── RiskSignals & ExceptionCases for FG ──
L("// ── FG RiskSignals & ExceptionCases ─────────────────────────")
exc_count = 0
seen_exc_batches = set()
for b in fg_batches:
    bno = b["batchNo"]
    if bno in seen_exc_batches:
        continue
    sd = b["storageDays"]
    is_frozen = b["releaseStatus"] == "Frozen"
    is_yellow = sd and 61 <= sd < 90
    is_red    = sd and sd >= 90

    if not (is_frozen or is_yellow or is_red):
        continue
    seen_exc_batches.add(bno)

    if is_frozen:
        rule_code = "FG_FREEZE_STATUS"
        sev       = "High"
        risk_type = "FrozenBatch"
        reason    = f"批次 {bno} 已冻结（破箱）"
    elif is_red:
        rule_code = "FG_90D_SHELF_LIFE"
        sev       = "Critical"
        risk_type = "ShelfLifeExpired"
        reason    = f"批次 {bno} 库龄 {sd} 天，已超过90天上限，需冻结并等待宝洁处理意见"
    else:
        rule_code = "FG_60D_YELLOW_WARN"
        sev       = "Medium"
        risk_type = "ShelfLifeWarning"
        reason    = f"批次 {bno} 库龄 {sd} 天，处于61–89天黄色预警区间"

    exc_count += 1
    exc_id  = f"EXC-{SNAPSHOT_DATE}-FG-{bno}"
    risk_id = f"RS-{SNAPSHOT_DATE}-FG-{bno}"

    L(f"MERGE (rs:RiskSignal {{riskSignalId: {cy_str(risk_id)}}})")
    L(f"  SET rs.riskSignalType = {cy_str(risk_type)},")
    L(f"      rs.batchNo = {cy_str(bno)},")
    L(f"      rs.storageDays = {sd or 'null'};")
    L()
    L(f"MERGE (exc:ExceptionCase {{exceptionId: {cy_str(exc_id)}}})")
    L(f"  SET exc.ruleCode = {cy_str(rule_code)},")
    L(f"      exc.severity = {cy_str(sev)},")
    L(f"      exc.status = 'Open',")
    L(f"      exc.triggerReason = {cy_str(reason)},")
    L(f"      exc.createdAt = datetime('{SNAPSHOT_DATE}T09:00:00'),")
    L(f"      exc.baselineDate = {cy_date(SNAPSHOT_DATE)};")
    L(f"WITH exc")
    L(f"MATCH (r:Rule {{ruleCode: {cy_str(rule_code)}}})")
    L(f"MERGE (exc)-[:TRIGGERED_BY]->(r);")
    L(f"WITH exc")
    L(f"MATCH (b:Batch {{batchNo: {cy_str(bno)}}})")
    L(f"MERGE (exc)-[:ABOUT]->(b);")
    L(f"WITH exc")
    L(f"MATCH (rs:RiskSignal {{riskSignalId: {cy_str(risk_id)}}})")
    L(f"MERGE (exc)-[:HAS_RISK_SIGNAL]->(rs);")
    L(f"WITH exc")
    L(f"MATCH (src:SourceFile {{sourceFileId: 'SRC-FG-INV-2026-04-14'}})")
    L(f"MERGE (exc)-[:DERIVED_FROM]->(src);")
    L()

print(f"  {exc_count} FG exception cases generated")

# ── RM Material (soap noodles) ──
L("// ── Raw Material: Soap Noodles (皂粒) ──────────────────────")
L("MERGE (mat_soap:Material {materialCode: '21170675'})")
L("  SET mat_soap.name = '宝洁皂粒21170675',")
L("      mat_soap.shelfLifeDays = 60,")
L("      mat_soap.materialType = 'RM',")
L("      mat_soap.uom = 'MT',")
L("      mat_soap.activeFlag = true;")
L()

seen_soap = set()
for b in soap_batches:
    bno = b["batchNo"]
    if bno in seen_soap:
        continue
    seen_soap.add(bno)
    pd_cy  = cy_date(b["productionDate"]) if b["productionDate"] else "null"
    ub_cy  = cy_date(b["useByDate"])      if b["useByDate"]      else "null"
    sd     = round(b["storageDays"], 1) if b["storageDays"] is not None else "null"
    loc_wh = {"在途库存": "WH-RM-TRANSIT", "车间库存": "WH-WS-DG", "仓库库存": "WH-RM-DG"}.get(b["location"], "WH-RM-DG")

    L(f"MERGE (rb:Batch {{batchNo: {cy_str(bno)}}})")
    L(f"  SET rb.productionDate = {pd_cy},")
    L(f"      rb.expiryDate = {ub_cy},")
    L(f"      rb.storageDays = {sd},")
    L(f"      rb.qtyMT = {b['qtyMT']},")
    L(f"      rb.producibleBoxes = {round(b['producibleBoxes'], 2)},")
    L(f"      rb.location = {cy_str(b['location'])},")
    L(f"      rb.releaseStatus = 'Available',")
    L(f"      rb.sourceType = 'RM';")
    L(f"WITH rb")
    L(f"MATCH (mat:Material {{materialCode: '21170675'}})")
    L(f"MERGE (rb)-[:BELONGS_TO_MATERIAL]->(mat);")
    L()

# ── RM/PM Materials from 物料库龄 ──
L("// ── RM/PM Materials (物料库龄) ───────────────────────────────")
for mcode, mdata in rm_materials.items():
    L(f"MERGE (m:Material {{materialCode: {cy_str(mcode)}}})")
    L(f"  SET m.name = {cy_str(mdata['name'])},")
    L(f"      m.spec = {cy_str(mdata['spec'])},")
    L(f"      m.uom = {cy_str(mdata['uom'])},")
    L(f"      m.shelfLifeDays = {mdata['shelfLifeDays'] or 'null'},")
    L(f"      m.materialType = 'RM',")
    L(f"      m.activeFlag = true;")
    L()

# RM Batches from 物料库龄 (only those with current stock > 0)
L("// ── RM Batches with active stock (物料库龄) ──────────────────")
active_rm = [b for b in rm_batches if b["totalQty"] > 0]
seen_rm_batch = set()
rm_exc_count = 0
for b in active_rm:
    bno = b["batchNo"]
    if bno in seen_rm_batch:
        continue
    seen_rm_batch.add(bno)
    pd_cy  = cy_date(b["productionDate"]) if b["productionDate"] else "null"
    rd_cy  = cy_date(b["receiveDate"])    if b["receiveDate"]    else "null"
    exp_cy = cy_date(b["expiryDate"])     if b["expiryDate"]     else "null"
    warn   = b["warning"]

    L(f"MERGE (rb:Batch {{batchNo: {cy_str(bno)}}})")
    L(f"  SET rb.productionDate = {pd_cy},")
    L(f"      rb.receiveDate = {rd_cy},")
    L(f"      rb.expiryDate = {exp_cy},")
    L(f"      rb.warehouseQty = {b['warehouseQty']},")
    L(f"      rb.workshopQty = {b['workshopQty']},")
    L(f"      rb.totalQty = {b['totalQty']},")
    L(f"      rb.expiryWarning = {cy_str(warn)},")
    L(f"      rb.releaseStatus = {cy_str(b['releaseStatus'])},")
    L(f"      rb.sourceType = 'RM';")
    L(f"WITH rb")
    L(f"MATCH (mat:Material {{materialCode: {cy_str(b['materialCode'])}}})")
    L(f"MERGE (rb)-[:BELONGS_TO_MATERIAL]->(mat);")
    L()

    # ExceptionCase if warning
    if warn == "Yes":
        rm_exc_count += 1
        exc_id  = f"EXC-{SNAPSHOT_DATE}-RM-{bno}"
        risk_id = f"RS-{SNAPSHOT_DATE}-RM-{bno}"
        reason  = f"RM批次 {bno} 效期预警（有效期不足90天），需评估是否阻断生产建议"
        L(f"MERGE (rs:RiskSignal {{riskSignalId: {cy_str(risk_id)}}})")
        L(f"  SET rs.riskSignalType = 'ExpiryWarning', rs.batchNo = {cy_str(bno)};")
        L(f"MERGE (exc:ExceptionCase {{exceptionId: {cy_str(exc_id)}}})")
        L(f"  SET exc.ruleCode = 'RM_EXPIRY_WARN',")
        L(f"      exc.severity = 'High',")
        L(f"      exc.status = 'Open',")
        L(f"      exc.triggerReason = {cy_str(reason)},")
        L(f"      exc.createdAt = datetime('{SNAPSHOT_DATE}T09:00:00'),")
        L(f"      exc.baselineDate = {cy_date(SNAPSHOT_DATE)};")
        L(f"WITH exc")
        L(f"MATCH (r:Rule {{ruleCode: 'RM_EXPIRY_WARN'}})")
        L(f"MERGE (exc)-[:TRIGGERED_BY]->(r);")
        L(f"WITH exc")
        L(f"MATCH (rb:Batch {{batchNo: {cy_str(bno)}}})")
        L(f"MERGE (exc)-[:ABOUT]->(rb);")
        L(f"WITH exc")
        L(f"MATCH (rs:RiskSignal {{riskSignalId: {cy_str(risk_id)}}})")
        L(f"MERGE (exc)-[:HAS_RISK_SIGNAL]->(rs);")
        L(f"WITH exc")
        L(f"MATCH (src:SourceFile {{sourceFileId: 'SRC-RM-AGING-2026-04'}})")
        L(f"MERGE (exc)-[:DERIVED_FROM]->(src);")
        L()

print(f"  {len(active_rm)} active RM batches, {rm_exc_count} RM exception cases")

# ── DailyPlan (production plan records, April 2026) ──
L("// ── DailyPlan & ProductionRecord (April 2026) ───────────────")
for i, pr in enumerate(prod_records):
    dt_s   = pr["datetime"].strftime("%Y-%m-%dT%H:%M:%S")
    date_s = pr["datetime"].strftime("%Y-%m-%d")
    plan_id = f"PLAN-{dt_s.replace(':', '').replace('-', '')[:15]}-{i}"
    rec_id  = f"PRODREC-{dt_s.replace(':', '').replace('-', '')[:15]}-{i}"
    pcode   = pr["productCode"]

    L(f"MERGE (dp:DailyPlan {{dailyPlanId: {cy_str(plan_id)}}})")
    L(f"  SET dp.planDate = {cy_date(date_s)},")
    L(f"      dp.planQty = {pr['planQty']},")
    L(f"      dp.planMSU = {round(pr['planMSU'], 6)},")
    L(f"      dp.lineCode = 'LINE-05';")
    L(f"WITH dp")
    L(f"MATCH (p:Product {{productCode: {cy_str(pcode)}}})")
    L(f"MERGE (dp)-[:PLANS_PRODUCT]->(p);")
    L()

    if pr["actualQty"] > 0:
        L(f"MERGE (rec:ProductionRecord {{productionRecordId: {cy_str(rec_id)}}})")
        L(f"  SET rec.productionDate = {cy_date(date_s)},")
        L(f"      rec.productionDatetime = datetime('{dt_s}'),")
        L(f"      rec.actualQty = {pr['actualQty']},")
        L(f"      rec.actualMSU = {round(pr['actualMSU'], 6)},")
        L(f"      rec.lineCode = 'LINE-05';")
        L(f"WITH rec")
        L(f"MATCH (p:Product {{productCode: {cy_str(pcode)}}})")
        L(f"MERGE (rec)-[:PRODUCES]->(p);")
        L()

print(f"  {len(prod_records)} daily plan + production record pairs generated")

# ── Write output ──
OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
with open(OUT_FILE, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print(f"\nDone → {OUT_FILE}")
print(f"Total lines: {len(lines)}")
