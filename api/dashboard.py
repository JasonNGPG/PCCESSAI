"""
Dashboard aggregator — one-shot snapshot for the frontend.

Returns a JSON structure consumed by script.js:
  {
    "snapshot_date": "2026-05-07",   # 最新库存快照日期（自动从 Neo4j 读取）
    "overview":   { ...counts... },  # 各节点类型总数
    "daily":      { alerts, triggers, exceptions },  # 每日运营指标
    "dds":        { decisions, actions },  # 近期 DDS 会议决策
    "cycle":      { ...placeholder... },  # 盘点（Phase 2 占位）
    "graph":      { node_counts, rel_counts, sample_rels },  # 图谱规模
    "alerts":     [ {variant, title, items} ]  # 实时预警卡片
  }
"""

from __future__ import annotations

from api.nl_router import run_cypher, get_snapshot_date


# ── Cypher 查询常量 ────────────────────────────────────────────────────────────
# 所有查询都定义为模块级常量，方便独立测试和修改

# 统计各节点类型的实例数（用于 Overview 卡片和知识图谱规模展示）
CY_OVERVIEW = """
MATCH (n) WITH labels(n)[0] AS lbl, count(*) AS c
RETURN lbl, c
"""

# 按最新快照日期统计 FG 批次的库龄分布（红/黄/绿）
# ageDays = 生产日期到快照日期的天数差 +1（生产当日计为第1天）
CY_DAILY_AGE = """
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG'
  AND NOT b.releaseStatus IN ['Frozen', 'Hold', 'Broken', '冻结', '冻结破箱', '破箱']
WITH b, inv, duration.inDays(b.productionDate, inv.snapshotDate).days + 1 AS ageDays
RETURN
  sum(CASE WHEN ageDays >= 90                  THEN 1 ELSE 0 END) AS red,
  sum(CASE WHEN ageDays >= 61 AND ageDays < 90 THEN 1 ELSE 0 END) AS yellow,
  sum(CASE WHEN ageDays < 61                   THEN 1 ELSE 0 END) AS green,
  count(*)                                                         AS total
"""

# 按 SKU 汇总 MSU 库存，统计超过 115 阈值的 SKU 数量
CY_DAILY_MSU = """
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG'
WITH p, sum(coalesce(inv.msu,0)) AS totalMSU
RETURN
  count(p) AS skuCount,
  sum(CASE WHEN totalMSU >= 115 THEN 1 ELSE 0 END) AS over115,
  round(max(totalMSU), 2) AS topMSU
"""

# 查询所有未处理（Open）异常，按严重程度排序
CY_DAILY_EXCEPTIONS = """
MATCH (exc:ExceptionCase)-[:TRIGGERED_BY]->(r:Rule)
WHERE exc.status = 'Open'
OPTIONAL MATCH (exc)-[:ABOUT]->(b:Batch)
OPTIONAL MATCH (b)-[:BELONGS_TO_PRODUCT]->(bp:Product)
OPTIONAL MATCH (exc)-[:ABOUT]->(dp:Product)
RETURN exc.exceptionId              AS id,
       exc.severity                 AS severity,
       r.ruleCode                   AS rule,
       exc.triggerReason            AS reason,
       b.batchNo                    AS batch,
       coalesce(bp.name, dp.name)   AS product
ORDER BY
  CASE exc.severity
    WHEN 'Critical' THEN 1 WHEN 'High' THEN 2
    WHEN 'Medium'   THEN 3 ELSE 4 END
LIMIT 20
"""

# 查询库龄最长的黄色批次（Top 5，用于预警卡片和 Daily 页面表格）
CY_DAILY_TOP_YELLOW = """
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG'
  AND NOT b.releaseStatus IN ['Frozen', 'Hold', 'Broken', '冻结', '冻结破箱', '破箱']
WITH p, b, inv, duration.inDays(b.productionDate, inv.snapshotDate).days + 1 AS ageDays
WHERE ageDays >= 61
RETURN p.name AS product, b.batchNo AS batch, ageDays AS age, inv.qty AS qty
ORDER BY ageDays DESC
LIMIT 5
"""

# 查询最近 5 条 DDS 会议决策记录（用于 DDS 页面和 Overview 决策日志）
CY_DDS = """
MATCH (m:DDSMeeting)-[:CAPTURES_DECISION]->(d:Decision)
OPTIONAL MATCH (d)-[:CREATES_ACTION_ITEM]->(a:ActionItem)
RETURN toString(m.meetingDate) AS date,
       d.owner    AS owner,
       d.decisionType AS type,
       d.comment  AS comment,
       a.owner    AS actionOwner,
       toString(a.dueDate) AS actionDue
ORDER BY m.meetingDate DESC
LIMIT 5
"""

# 各节点类型的实例数（用于图谱规模展示）
CY_GRAPH_NODES = """
MATCH (n) WITH labels(n)[0] AS lbl, count(*) AS c
RETURN lbl AS label, c AS count
ORDER BY c DESC
"""

# 各关系类型的数量（用于图谱规模展示）
CY_GRAPH_RELS = """
MATCH ()-[r]->() WITH type(r) AS t, count(*) AS c
RETURN t AS type, c AS count
ORDER BY c DESC
"""

# 关系模式采样（fromType → rel → toType 及数量，用于图谱关系表格）
CY_GRAPH_SAMPLE = """
MATCH (a)-[r]->(b)
RETURN labels(a)[0] AS fromType,
       type(r)      AS rel,
       labels(b)[0] AS toType,
       count(*)     AS cnt
ORDER BY cnt DESC
LIMIT 10
"""

# 全图数据视图（已移至 app.py /api/graph，此处保留备用）
CY_GRAPH_NETWORK = """
MATCH (a)-[r]->(b)
WITH a, r, b
LIMIT $limit
RETURN
  id(a)            AS fromId,
  labels(a)[0]     AS fromLabel,
  coalesce(a.name, a.productCode, a.materialCode, a.batchNo,
           a.ruleCode, a.exceptionId, a.snapshotId, a.decisionId,
           a.actionItemId, a.meetingId, a.sourceFileId,
           a.plantCode, a.warehouseCode, a.lineCode,
           a.productionRecordId, a.planId,
           toString(id(a))) AS fromName,
  type(r)          AS rel,
  id(b)            AS toId,
  labels(b)[0]     AS toLabel,
  coalesce(b.name, b.productCode, b.materialCode, b.batchNo,
           b.ruleCode, b.exceptionId, b.snapshotId, b.decisionId,
           b.actionItemId, b.meetingId, b.sourceFileId,
           b.plantCode, b.warehouseCode, b.lineCode,
           b.productionRecordId, b.planId,
           toString(id(b))) AS toName
"""

# 冻结/破箱批次详情（含库龄，按库龄降序，用于预警卡片）
CY_FROZEN = """
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap)
  AND b.releaseStatus IN ['Frozen', 'Blocked', '冻结', '冻结破箱', '破箱']
WITH p, b, inv, duration.inDays(b.productionDate, date($snap)).days + 1 AS ageDays
RETURN p.productCode AS pCode,
       p.name        AS product,
       b.batchNo     AS batch,
       b.releaseStatus AS status,
       ageDays       AS age,
       inv.qty       AS qty
ORDER BY ageDays DESC
"""

# 排产计划（按生产线，含 CHANGE OVER，仅今天及往后；若今天无计划则回退到前一天）
CY_PRODUCTION_PLAN = """
OPTIONAL MATCH (check:DailyPlan)
WHERE check.planTime >= datetime($snap + 'T00:00:00')
WITH CASE WHEN count(check) > 0 THEN datetime($snap + 'T00:00:00')
          ELSE datetime($snap + 'T00:00:00') - duration({days: 1}) END AS cutoff
MATCH (plan:DailyPlan)
WHERE plan.planTime >= cutoff
OPTIONAL MATCH (plan)-[:PLANS_PRODUCT]->(p:Product)
WITH plan, p
ORDER BY plan.line, plan.planTime
RETURN plan.line                              AS line,
       toString(plan.planDate)                AS planDate,
       toString(plan.planTime)                AS planTime,
       toString(plan.endTime)                 AS endTime,
       plan.isChangeOver                      AS isChangeOver,
       CASE WHEN plan.isChangeOver THEN 'CHANGE OVER'
            ELSE coalesce(p.name, plan.productName) END AS product,
       CASE WHEN plan.isChangeOver THEN null ELSE p.productCode END AS productCode,
       CASE WHEN plan.isChangeOver THEN null ELSE round(plan.planMSU, 4) END   AS planMSU,
       CASE WHEN plan.isChangeOver THEN null ELSE round(plan.actualMSU, 4) END AS actualMSU,
       CASE WHEN plan.isChangeOver THEN null ELSE round(plan.remainingMSU, 4) END AS remainingMSU
"""

# 发运计划明细（关联产品名称）
CY_SHIPMENT_PLAN = """
MATCH (sp:ShipmentPlan)-[:SHIPS_PRODUCT]->(p:Product)
RETURN p.productCode    AS productCode,
       p.name           AS product,
       sp.plannedQtyCS  AS plannedQtyCS,
       round(sp.plannedMSU, 4) AS plannedMSU
ORDER BY sp.plannedMSU DESC
"""

# MSU 组成（总库存做分母）：E303、计划发运、冻结报警、库龄报警、正常库存
CY_MSU_COMPOSITION = """
CALL {
  MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
  WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG'
  WITH inv, b, p, duration.inDays(b.productionDate, inv.snapshotDate).days + 1 AS ageDays
  RETURN round(sum(coalesce(inv.msu, 0)), 4) AS totalMSU,
         round(sum(CASE WHEN p.msuFactor > 0
                        THEN coalesce(inv.e303Qty, 0) / p.msuFactor ELSE 0 END), 4) AS e303MSU,
         round(sum(CASE WHEN b.releaseStatus IN ['冻结', '冻结破箱', '破箱'] AND p.msuFactor > 0
                        THEN coalesce(inv.qty, 0) / p.msuFactor ELSE 0 END), 4) AS frozenMSU,
         round(sum(CASE WHEN ageDays > 60
                        AND NOT b.releaseStatus IN ['冻结', '冻结破箱', '破箱', 'Frozen', 'Hold', 'Broken']
                        AND p.msuFactor > 0
                        THEN coalesce(inv.qty, 0) / p.msuFactor ELSE 0 END), 4) AS agingMSU
}
CALL {
  MATCH (sp:ShipmentPlan)
  RETURN round(sum(coalesce(sp.plannedMSU, 0)), 4) AS planShipMSU
}
RETURN totalMSU, e303MSU, planShipMSU, frozenMSU, agingMSU
"""

# 库存放行状态分布（放行/未放行/冻结，总库存做分母）
CY_RELEASE_STATUS = """
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG' AND p.msuFactor > 0
RETURN round(sum(coalesce(inv.qty, 0) / p.msuFactor), 4) AS totalMSU,
       round(sum(CASE WHEN b.releaseStatus = '已放行'
                      THEN coalesce(inv.qty, 0) / p.msuFactor ELSE 0 END), 4) AS releasedMSU,
       round(sum(CASE WHEN b.releaseStatus IN ['冻结', '冻结破箱', '破箱']
                      THEN coalesce(inv.qty, 0) / p.msuFactor ELSE 0 END), 4) AS frozenMSU,
       round(sum(CASE WHEN NOT b.releaseStatus IN ['已放行', '冻结', '冻结破箱', '破箱']
                      THEN coalesce(inv.qty, 0) / p.msuFactor ELSE 0 END), 4) AS unreleasedMSU
"""

# MSU 组成（按 SKU）：每个 SKU 的总库存、计划产量(剩余)、计划发运、E303库存
CY_MSU_BY_SKU = """
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG'
WITH p,
     round(sum(coalesce(inv.msu, 0)), 4) AS totalMSU,
     round(sum(CASE WHEN p.msuFactor > 0 THEN coalesce(inv.e303Qty, 0) / p.msuFactor ELSE 0 END), 4) AS e303MSU
CALL {
  WITH p
  OPTIONAL MATCH (dp:DailyPlan)-[:PLANS_PRODUCT]->(p) WHERE NOT dp.isChangeOver
  RETURN round(sum(coalesce(dp.remainingMSU, 0)), 4) AS planProdMSU
}
CALL {
  WITH p
  OPTIONAL MATCH (sp:ShipmentPlan)-[:SHIPS_PRODUCT]->(p)
  RETURN round(sum(coalesce(sp.plannedMSU, 0)), 4) AS planShipMSU
}
WITH p, totalMSU, e303MSU, planProdMSU, planShipMSU
WHERE totalMSU > 0
RETURN p.name AS product, p.productCode AS code, totalMSU, planProdMSU, planShipMSU, e303MSU
ORDER BY totalMSU DESC
"""


# ── 数据聚合主函数 ─────────────────────────────────────────────────────────────
async def get_dashboard() -> dict:
    """
    并行执行全部 10 条 Cypher，组装前端仪表盘所需的完整数据结构。
    snapshot_date 动态读取（不再硬编码），每次导入新文件后自动更新。
    Neo4j 不可达时返回 error 字段，前端可据此显示离线提示。
    """
    snap = await get_snapshot_date()   # 从 Neo4j 读取 max(snapshotDate)
    p = {"snap": snap}                 # 传给所有需要快照日期过滤的 Cypher

    try:
        overview_rows  = await run_cypher(CY_OVERVIEW)           # 节点类型计数
        age_rows       = await run_cypher(CY_DAILY_AGE, p)       # 库龄红/黄/绿
        msu_rows       = await run_cypher(CY_DAILY_MSU, p)       # MSU 汇总
        exc_rows       = await run_cypher(CY_DAILY_EXCEPTIONS)   # Open 异常
        top_yellow     = await run_cypher(CY_DAILY_TOP_YELLOW, p)# 库龄最长 Top5
        dds_rows       = await run_cypher(CY_DDS)                # DDS 决策记录
        node_counts    = await run_cypher(CY_GRAPH_NODES)        # 图谱节点计数
        rel_counts     = await run_cypher(CY_GRAPH_RELS)         # 图谱关系计数
        sample_rels    = await run_cypher(CY_GRAPH_SAMPLE)       # 关系模式采样
        frozen_rows    = await run_cypher(CY_FROZEN, p)          # 冻结批次详情（含库龄）
        msu_comp_rows  = await run_cypher(CY_MSU_COMPOSITION, p) # MSU 组成（按模块）
        msu_sku_rows   = await run_cypher(CY_MSU_BY_SKU, p)      # MSU 组成（按 SKU）
        prod_plan_rows = await run_cypher(CY_PRODUCTION_PLAN, p)  # 排产计划
        ship_plan_rows = await run_cypher(CY_SHIPMENT_PLAN)       # 发运计划
        rel_status_rows = await run_cypher(CY_RELEASE_STATUS, p)  # 放行状态分布
    except Exception as exc:
        # Neo4j 连接失败时返回最小结构，前端可据 error 字段显示离线提示
        return {
            "error": f"Neo4j connection failed: {exc}",
            "snapshot_date": snap,
        }

    # 将节点计数列表转为 {标签: 数量} 字典，方便前端按名称取值
    node_map = {r["lbl"]: r["c"] for r in overview_rows if r["lbl"]}

    # 取第一行或兜底默认值（防止数据库为空时 KeyError）
    age = age_rows[0] if age_rows else {"red": 0, "yellow": 0, "green": 0, "total": 0}
    msu = msu_rows[0] if msu_rows else {"skuCount": 0, "over115": 0, "topMSU": 0}
    frozen_count = len(frozen_rows)

    # MSU 组成数据
    msu_comp = msu_comp_rows[0] if msu_comp_rows else {"totalMSU": 0, "e303MSU": 0, "planShipMSU": 0, "frozenMSU": 0, "agingMSU": 0}

    # 排产计划按生产线分组
    prod_plan_by_line = {}
    for r in prod_plan_rows:
        line = r.get("line", "未知")
        prod_plan_by_line.setdefault(line, []).append(r)

    # 生成预警卡片列表（warning 型 + action 型）
    alerts = _build_alerts(age, msu, exc_rows, top_yellow, frozen_rows)

    return {
        "snapshot_date": snap,
        "overview": {
            "node_counts": node_map,
            "total_batches":   node_map.get("Batch", 0),
            "total_products":  node_map.get("Product", 0),
            "total_materials": node_map.get("Material", 0),
            "total_exceptions": node_map.get("ExceptionCase", 0),
        },
        "daily": {
            "age": age,
            "msu": msu,
            "frozen_count": frozen_count,
            "frozen_batches": frozen_rows,
            "exceptions": exc_rows,
            "top_yellow": top_yellow,
            "production_plan": prod_plan_by_line,
            "shipment_plan": ship_plan_rows,
        },
        "dds": {
            "decisions": dds_rows,
            "msu_composition": msu_comp,
            "msu_by_sku": msu_sku_rows,
            "release_status": rel_status_rows[0] if rel_status_rows else {"totalMSU": 0, "releasedMSU": 0, "frozenMSU": 0, "unreleasedMSU": 0},
        },
        "cycle": {
            "placeholder": True,
            "note": "Cycle Count data not yet imported — Phase 2 scope.",
        },
        "graph": {
            "node_counts": node_counts,
            "rel_counts":  rel_counts,
            "sample_rels": sample_rels,
        },
        "alerts": alerts,
    }


def _build_alerts(age: dict, msu: dict, exc_rows: list, top_yellow: list, frozen_rows: list) -> list:
    """
    将 Neo4j 查询结果翻译为前端预警卡片列表。
    返回两张卡片：
    - warning 型：库龄/MSU/冻结状态摘要
    - action 型：需要跟进的 Open ExceptionCase（最多 3 条）
    """
    red     = age.get("red", 0)
    yellow  = age.get("yellow", 0)
    over115 = msu.get("over115", 0)
    frozen_count = len(frozen_rows)

    # 构建 warning 类预警条目
    warning_items = []
    if red > 0:
        warning_items.append(f"🔴 {red} 个 FG 批次库龄已达 90 天，需立即处理。")
    if yellow > 0:
        top = top_yellow[0] if top_yellow else None
        if top:
            warning_items.append(
                f"🟡 {yellow} 个批次进入 61-89 天黄色预警区间，"
                f"最高 {top['age']} 天（{top['product']} / 批次 {top['batch']}）。"
            )
        else:
            warning_items.append(f"🟡 {yellow} 个批次进入 61-89 天黄色预警。")
    if over115 > 0:
        warning_items.append(f"⚠️ {over115} 个 SKU 当前库存 MSU 超过 115 阈值。")
    if frozen_count > 0:
        top_f = frozen_rows[0]
        warning_items.append(
            f"🧊 {frozen_count} 个批次处于冻结/破箱状态，"
            f"库龄最长 {top_f['age']} 天"
            f"（{top_f['product']} [{top_f['pCode']}] / 批次 {top_f['batch']}）。"
        )
    if not warning_items:
        warning_items.append("✅ 当前无高优先级预警。")

    # 构建 action 类条目（来自 Open ExceptionCase，最多取 3 条）
    action_items = []
    for e in exc_rows[:3]:
        action_items.append(
            f"[{e['severity']}] {e['rule']} — {e['product'] or ''} "
            f"批次 {e['batch'] or ''}：{e['reason']}"
        )
    if not action_items:
        action_items.append("暂无需要处理的 ExceptionCase。")

    return [
        {"variant": "warning", "title": "今日预警（来自图数据库）", "items": warning_items},
        {"variant": "action",  "title": "建议动作（来自 ExceptionCase）", "items": action_items},
    ]


CY_OVERVIEW = """
MATCH (n) WITH labels(n)[0] AS lbl, count(*) AS c
RETURN lbl, c
"""

CY_DAILY_AGE = """
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG'
  AND NOT b.releaseStatus IN ['Frozen', 'Hold', 'Broken', '冻结', '冻结破箱', '破箱']
WITH b, inv, duration.inDays(b.productionDate, inv.snapshotDate).days + 1 AS ageDays
RETURN
  sum(CASE WHEN ageDays >= 90                  THEN 1 ELSE 0 END) AS red,
  sum(CASE WHEN ageDays >= 61 AND ageDays < 90 THEN 1 ELSE 0 END) AS yellow,
  sum(CASE WHEN ageDays < 61                   THEN 1 ELSE 0 END) AS green,
  count(*)                                                         AS total
"""

CY_DAILY_MSU = """
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG'
WITH p, sum(coalesce(inv.msu,0)) AS totalMSU
RETURN
  count(p) AS skuCount,
  sum(CASE WHEN totalMSU >= 115 THEN 1 ELSE 0 END) AS over115,
  round(max(totalMSU), 2) AS topMSU
"""

CY_DAILY_EXCEPTIONS = """
MATCH (exc:ExceptionCase)-[:TRIGGERED_BY]->(r:Rule)
WHERE exc.status = 'Open'
OPTIONAL MATCH (exc)-[:ABOUT]->(b:Batch)
OPTIONAL MATCH (b)-[:BELONGS_TO_PRODUCT]->(bp:Product)
OPTIONAL MATCH (exc)-[:ABOUT]->(dp:Product)
RETURN exc.exceptionId              AS id,
       exc.severity                 AS severity,
       r.ruleCode                   AS rule,
       exc.triggerReason            AS reason,
       b.batchNo                    AS batch,
       coalesce(bp.name, dp.name)   AS product
ORDER BY
  CASE exc.severity
    WHEN 'Critical' THEN 1 WHEN 'High' THEN 2
    WHEN 'Medium'   THEN 3 ELSE 4 END
LIMIT 20
"""

CY_DAILY_TOP_YELLOW = """
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG'
  AND NOT b.releaseStatus IN ['Frozen', 'Hold', 'Broken', '冻结', '冻结破箱', '破箱']
WITH p, b, inv, duration.inDays(b.productionDate, inv.snapshotDate).days + 1 AS ageDays
WHERE ageDays >= 61
RETURN p.name AS product, b.batchNo AS batch, ageDays AS age, inv.qty AS qty
ORDER BY ageDays DESC
LIMIT 5
"""

CY_DDS = """
MATCH (m:DDSMeeting)-[:CAPTURES_DECISION]->(d:Decision)
OPTIONAL MATCH (d)-[:CREATES_ACTION_ITEM]->(a:ActionItem)
RETURN toString(m.meetingDate) AS date,
       d.owner    AS owner,
       d.decisionType AS type,
       d.comment  AS comment,
       a.owner    AS actionOwner,
       toString(a.dueDate) AS actionDue
ORDER BY m.meetingDate DESC
LIMIT 5
"""

CY_GRAPH_NODES = """
MATCH (n) WITH labels(n)[0] AS lbl, count(*) AS c
RETURN lbl AS label, c AS count
ORDER BY c DESC
"""

CY_GRAPH_RELS = """
MATCH ()-[r]->() WITH type(r) AS t, count(*) AS c
RETURN t AS type, c AS count
ORDER BY c DESC
"""

CY_GRAPH_SAMPLE = """
MATCH (a)-[r]->(b)
RETURN labels(a)[0] AS fromType,
       type(r)      AS rel,
       labels(b)[0] AS toType,
       count(*)     AS cnt
ORDER BY cnt DESC
LIMIT 10
"""

CY_GRAPH_NETWORK = """
MATCH (a)-[r]->(b)
WITH a, r, b
LIMIT $limit
RETURN
  id(a)            AS fromId,
  labels(a)[0]     AS fromLabel,
  coalesce(a.name, a.productCode, a.materialCode, a.batchNo,
           a.ruleCode, a.exceptionId, a.snapshotId, a.decisionId,
           a.actionItemId, a.meetingId, a.sourceFileId,
           a.plantCode, a.warehouseCode, a.lineCode,
           a.productionRecordId, a.planId,
           toString(id(a))) AS fromName,
  type(r)          AS rel,
  id(b)            AS toId,
  labels(b)[0]     AS toLabel,
  coalesce(b.name, b.productCode, b.materialCode, b.batchNo,
           b.ruleCode, b.exceptionId, b.snapshotId, b.decisionId,
           b.actionItemId, b.meetingId, b.sourceFileId,
           b.plantCode, b.warehouseCode, b.lineCode,
           b.productionRecordId, b.planId,
           toString(id(b))) AS toName
"""

CY_FROZEN = """
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap)
  AND b.releaseStatus IN ['Frozen', 'Blocked', '冻结', '冻结破箱', '破箱']
WITH p, b, inv, duration.inDays(b.productionDate, date($snap)).days + 1 AS ageDays
RETURN p.productCode AS pCode,
       p.name        AS product,
       b.batchNo     AS batch,
       b.releaseStatus AS status,
       ageDays       AS age,
       inv.qty       AS qty
ORDER BY ageDays DESC
"""


# ── Aggregator ────────────────────────────────────────────────────────────────
async def get_dashboard() -> dict:
    snap = await get_snapshot_date()
    p = {"snap": snap}

    try:
        overview_rows  = await run_cypher(CY_OVERVIEW)
        age_rows       = await run_cypher(CY_DAILY_AGE, p)
        msu_rows       = await run_cypher(CY_DAILY_MSU, p)
        exc_rows       = await run_cypher(CY_DAILY_EXCEPTIONS)
        top_yellow     = await run_cypher(CY_DAILY_TOP_YELLOW, p)
        dds_rows       = await run_cypher(CY_DDS)
        node_counts    = await run_cypher(CY_GRAPH_NODES)
        rel_counts     = await run_cypher(CY_GRAPH_RELS)
        sample_rels    = await run_cypher(CY_GRAPH_SAMPLE)
        frozen_rows    = await run_cypher(CY_FROZEN, p)
        msu_comp_rows  = await run_cypher(CY_MSU_COMPOSITION, p)
        msu_sku_rows   = await run_cypher(CY_MSU_BY_SKU, p)
        prod_plan_rows = await run_cypher(CY_PRODUCTION_PLAN, p)
        ship_plan_rows = await run_cypher(CY_SHIPMENT_PLAN)
        rel_status_rows = await run_cypher(CY_RELEASE_STATUS, p)
    except Exception as exc:
        return {
            "error": f"Neo4j connection failed: {exc}",
            "snapshot_date": snap,
        }

    # Flatten node counts into a dict
    node_map = {r["lbl"]: r["c"] for r in overview_rows if r["lbl"]}

    age = age_rows[0] if age_rows else {"red": 0, "yellow": 0, "green": 0, "total": 0}
    msu = msu_rows[0] if msu_rows else {"skuCount": 0, "over115": 0, "topMSU": 0}
    frozen_count = len(frozen_rows)
    msu_comp = msu_comp_rows[0] if msu_comp_rows else {"totalMSU": 0, "e303MSU": 0, "planShipMSU": 0, "frozenMSU": 0, "agingMSU": 0}

    prod_plan_by_line = {}
    for r in prod_plan_rows:
        line = r.get("line", "未知")
        prod_plan_by_line.setdefault(line, []).append(r)

    # Build alerts from real data
    alerts = _build_alerts(age, msu, exc_rows, top_yellow, frozen_rows)

    return {
        "snapshot_date": snap,
        "overview": {
            "node_counts": node_map,
            "total_batches":   node_map.get("Batch", 0),
            "total_products":  node_map.get("Product", 0),
            "total_materials": node_map.get("Material", 0),
            "total_exceptions": node_map.get("ExceptionCase", 0),
        },
        "daily": {
            "age": age,
            "msu": msu,
            "frozen_count": frozen_count,
            "frozen_batches": frozen_rows,
            "exceptions": exc_rows,
            "top_yellow": top_yellow,
            "production_plan": prod_plan_by_line,
            "shipment_plan": ship_plan_rows,
        },
        "dds": {
            "decisions": dds_rows,
            "msu_composition": msu_comp,
            "msu_by_sku": msu_sku_rows,
            "release_status": rel_status_rows[0] if rel_status_rows else {"totalMSU": 0, "releasedMSU": 0, "frozenMSU": 0, "unreleasedMSU": 0},
        },
        "cycle": {
            "placeholder": True,
            "note": "Cycle Count data not yet imported — Phase 2 scope.",
        },
        "graph": {
            "node_counts": node_counts,
            "rel_counts":  rel_counts,
            "sample_rels": sample_rels,
        },
        "alerts": alerts,
    }


def _build_alerts(age: dict, msu: dict, exc_rows: list, top_yellow: list, frozen_rows: list) -> list:
    """Translate real graph state into Overview/Daily alert cards."""
    red     = age.get("red", 0)
    yellow  = age.get("yellow", 0)
    over115 = msu.get("over115", 0)
    frozen_count = len(frozen_rows)

    warning_items = []
    if red > 0:
        warning_items.append(f"🔴 {red} 个 FG 批次库龄已达 90 天，需立即处理。")
    if yellow > 0:
        top = top_yellow[0] if top_yellow else None
        if top:
            warning_items.append(
                f"🟡 {yellow} 个批次进入 61-89 天黄色预警区间，"
                f"最高 {top['age']} 天（{top['product']} / 批次 {top['batch']}）。"
            )
        else:
            warning_items.append(f"🟡 {yellow} 个批次进入 61-89 天黄色预警。")
    if over115 > 0:
        warning_items.append(f"⚠️ {over115} 个 SKU 当前库存 MSU 超过 115 阈值。")
    if frozen_count > 0:
        top_f = frozen_rows[0]
        warning_items.append(
            f"🧊 {frozen_count} 个批次处于冻结/破箱状态，"
            f"库龄最长 {top_f['age']} 天"
            f"（{top_f['product']} [{top_f['pCode']}] / 批次 {top_f['batch']}）。"
        )
    if not warning_items:
        warning_items.append("✅ 当前无高优先级预警。")

    action_items = []
    for e in exc_rows[:3]:
        action_items.append(
            f"[{e['severity']}] {e['rule']} — {e['product'] or ''} "
            f"批次 {e['batch'] or ''}：{e['reason']}"
        )
    if not action_items:
        action_items.append("暂无需要处理的 ExceptionCase。")

    return [
        {"variant": "warning", "title": "今日预警（来自图数据库）", "items": warning_items},
        {"variant": "action",  "title": "建议动作（来自 ExceptionCase）", "items": action_items},
    ]

