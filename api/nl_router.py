"""
NL → Cypher router for PCC ESS Agent.

Priority order:
  1. Intent detection via keyword rules
  2. Entity extraction (batch numbers, product keywords)
  3. Execute parameterised Cypher against Neo4j
  4. Format human-readable answer

Optional LLM upgrade:
  Set environment variable OPENAI_API_KEY to enable LLM-generated Cypher
  as a fallback for unrecognised intents.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import date
from typing import Any

from neo4j import AsyncGraphDatabase

# 屏蔽 Neo4j 驱动的 WARNING 级别通知（数据库缺少节点/属性时的无害提示）
logging.getLogger("neo4j").setLevel(logging.ERROR)

# ── Neo4j 连接配置 ────────────────────────────────────────────────────────────
# 优先读取环境变量，未设置时使用本地开发默认值
NEO4J_URI      = os.getenv("NEO4J_URI",  "bolt://localhost:7687")
NEO4J_USER     = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "changeme")

# 惰性单例驱动（首次调用时建立连接池）
_driver = None

def get_driver():
    """返回 Neo4j 异步驱动单例，避免重复建立连接池。"""
    global _driver
    if _driver is None:
        _driver = AsyncGraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    return _driver


async def run_cypher(cypher: str, params: dict | None = None) -> list[dict]:
    """在 Neo4j 中执行一条 Cypher，返回所有行的字典列表。"""
    driver = get_driver()
    async with driver.session(database="neo4j") as session:
        result = await session.run(cypher, params or {})
        records = await result.data()
        return records


# ── 快照日期缓存（自动从 Neo4j 读取，进程内缓存） ────────────────────────────
# 每次 Excel 成功导入后 excel_importer 会调用 invalidate_snapshot_cache() 清除缓存，
# 下次 Copilot 查询时自动重新读取 max(snapshotDate)，无需手动修改代码
_snapshot_date_cache: str | None = None


async def get_snapshot_date() -> str:
    """Return the latest snapshotDate from Neo4j InventorySnapshot nodes.
    Result is cached until the process restarts or cache is cleared.
    Falls back to today's date if Neo4j is unreachable."""
    global _snapshot_date_cache
    if _snapshot_date_cache is not None:
        return _snapshot_date_cache   # 命中缓存，直接返回，避免重复查询
    try:
        rows = await run_cypher(
            "MATCH (inv:InventorySnapshot) "
            "RETURN toString(max(inv.snapshotDate)) AS snap"
        )
        snap = rows[0]["snap"] if rows and rows[0]["snap"] else None
        if snap:
            _snapshot_date_cache = snap
            return snap
    except Exception:
        pass  # Neo4j 不可达时降级为今天日期
    return date.today().isoformat()


def invalidate_snapshot_cache() -> None:
    """每次导入新 Excel 后调用，让下次查询重新从 Neo4j 读取最新快照日期。"""
    global _snapshot_date_cache
    _snapshot_date_cache = None


# 服务启动时固定的今日日期（用于 LLM prompt；快照日期另行动态读取）
TODAY = date.today().isoformat()


# ── 意图目录 ──────────────────────────────────────────────────────────────────
# 每条意图包含：
#   name     — 意图标识符（也作为 _summarise 的分支键）
#   keywords — 触发词列表（中英文均可，大小写不敏感）
#   label    — 回答头部标题
#   cypher   — 对应的 Cypher 模板（使用 $snap / $today / $entity 参数）
# 匹配顺序：从上到下，第一个命中即返回，不继续检查后续意图

INTENTS: list[dict] = [

    # ── 1. 库龄红色预警（≥90天）─────────────────────────────────────────
    {
        "name": "shelf_life_red",
        "keywords": ["90天", "红色", "red", "超期", "到期超90", "即将报废", "过期"],
        "label": "库龄红色预警（≥90天）",
        "cypher": """\
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG'  AND NOT b.releaseStatus IN ['Frozen', 'Hold', 'Broken', '冻结', '冻结破箱', '破箱']WITH p, b, inv,
     duration.inDays(b.productionDate, inv.snapshotDate).days AS ageDays
WHERE ageDays >= 90
RETURN p.productCode AS `产品代码`,
       p.name AS `产品`,
       b.batchNo AS `批次`,
       ageDays   AS `库龄天数`,
       inv.qty   AS `库存箱数`,
       toString(b.expiryDate) AS `到期日`
ORDER BY ageDays DESC""",
    },

    # ── 2. 库龄黄色预警（61-89天）───────────────────────────────────────
    {
        "name": "shelf_life_yellow",
        "keywords": ["61天", "黄色", "yellow", "库龄预警", "库龄风险", "快到期",
                     "shelf life", "库龄", "aging"],
        # 注：已移除 "预警"（2字过于宽泛，会拦截"有什么预警"等通用问题路由到此意图）
        "label": "库龄黄色预警（61-89天）",
        "cypher": """\
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG'  AND NOT b.releaseStatus IN ['Frozen', 'Hold', 'Broken', '冻结', '冻结破箱', '破箱']WITH p, b, inv,
     duration.inDays(b.productionDate, inv.snapshotDate).days AS ageDays
WHERE ageDays >= 61 AND ageDays < 90
RETURN p.productCode AS `产品代码`,
       p.name AS `产品`,
       b.batchNo AS `批次`,
       ageDays   AS `库龄天数`,
       inv.qty   AS `库存箱数`,
       toString(b.expiryDate) AS `到期日`
ORDER BY ageDays DESC""",
    },

    # ── 3. 全量库龄排行 ──────────────────────────────────────────────────
    {
        "name": "shelf_life_all",
        "keywords": ["所有库龄", "全部库龄", "库龄排行", "库龄最高", "存放最久",
                     "最老批次", "最旧批次"],
        "label": "FG 批次库龄全量排行",
        "cypher": """\
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG'  AND NOT b.releaseStatus IN ['Frozen', 'Hold', 'Broken', '冻结', '冻结破箱', '破箱']WITH p, b, inv,
     duration.inDays(b.productionDate, inv.snapshotDate).days AS ageDays
RETURN p.productCode AS `产品代码`,
       p.name AS `产品`,
       b.batchNo AS `批次`,
       ageDays   AS `库龄天数`,
       inv.qty   AS `库存箱数`,
       CASE WHEN ageDays >= 90 THEN '🔴 RED'
            WHEN ageDays >= 61 THEN '🟡 YELLOW'
            ELSE '🟢 GREEN' END AS `色阶`
ORDER BY ageDays DESC
LIMIT 20""",
    },

    # ── 4. 异常案例（ExceptionCase）─────────────────────────────────────
    {
        "name": "exceptions",
        "keywords": ["异常", "exception", "告警", "alert", "未处理",
                     "riskcase", "exceptioncase", "例外"],
        # 注：已移除 "open"（纯英文短词误触发）、"风险"（2字过于宽泛）
        "label": "未处理异常列表",
        "cypher": """\
MATCH (exc:ExceptionCase)-[:TRIGGERED_BY]->(r:Rule)
OPTIONAL MATCH (exc)-[:ABOUT]->(b:Batch)
OPTIONAL MATCH (b)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE exc.status = 'Open'
RETURN exc.exceptionId      AS `异常ID`,
       exc.severity         AS `严重度`,
       r.ruleCode           AS `规则`,
       exc.triggerReason    AS `原因`,
       b.batchNo            AS `批次`,
       p.productCode        AS `产品代码`,
       p.name               AS `产品`,
       toString(exc.createdAt) AS `创建时间`
ORDER BY
  CASE exc.severity
    WHEN 'Critical' THEN 1
    WHEN 'High'     THEN 2
    WHEN 'Medium'   THEN 3
    ELSE 4
  END""",
    },

    # ── 5. 冻结批次 ──────────────────────────────────────────────────────
    {
        "name": "frozen",
        "keywords": ["冻结", "frozen", "freeze", "blocked", "locked", "锁定"],
        "label": "冻结状态批次",
        "cypher": """\
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap)
  AND b.releaseStatus IN ['Frozen', 'Blocked', '冻结', '冻结破箱', '破箱']
RETURN p.name               AS `产品`,
       p.productCode        AS `产品代码`,
       b.batchNo            AS `批次`,
       b.releaseStatus      AS `状态`,
       duration.inDays(b.productionDate, date($snap)).days AS `库龄天数`,
       inv.qty              AS `库存箱数`,
       toString(b.productionDate) AS `生产日期`
ORDER BY `库龄天数` DESC""",
    },

    # ── 6. MSU 汇总 ──────────────────────────────────────────────────────
    {
        "name": "msu",
        "keywords": ["msu", "115", "毫升当量", "库存折算", "超库", "inventory msu"],
        "label": "SKU 库存 MSU 汇总",
        "cypher": """\
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG'
WITH p, sum(coalesce(inv.msu, 0)) AS totalMSU, sum(coalesce(inv.qty, 0)) AS totalQty, count(b) AS batchCount
RETURN p.productCode AS `产品代码`,
       p.name       AS `产品`,
       round(totalMSU, 2) AS `总MSU`,
       round(totalQty, 0) AS `总库存箱数`,
       batchCount   AS `批次数`,
       CASE WHEN totalMSU >= 115 THEN '🔴 超115 MSU' ELSE '✅ 正常' END AS MSU状态
ORDER BY totalMSU DESC""",
    },

    # ── 7. 生产计划 ──────────────────────────────────────────────────────
    {
        "name": "production_plan",
        "keywords": ["生产计划", "dailyplan", "排产", "生产安排", "计划产量", "生产排期", "剩余产量", "未完成产量", "当前生产"],
        "label": "每日生产计划",
        "cypher": """\
MATCH (plan:DailyPlan)
WHERE plan.planTime >= datetime($snap + 'T00:00:00') - duration({days: 1})
OPTIONAL MATCH (plan)-[:PLANS_PRODUCT]->(p:Product)
WITH plan, p
ORDER BY plan.line, plan.planTime
RETURN plan.line                              AS `生产线`,
       toString(plan.planTime)                AS `开始时间`,
       toString(plan.endTime)                 AS `截止时间`,
       CASE WHEN plan.isChangeOver THEN '⏸ CHANGE OVER'
            ELSE coalesce(p.name, plan.productName) END AS `产品`,
       CASE WHEN plan.isChangeOver THEN null ELSE round(plan.planMSU, 4) END   AS `计划MSU`,
       CASE WHEN plan.isChangeOver THEN null ELSE round(plan.actualMSU, 4) END AS `已完成MSU`,
       CASE WHEN plan.isChangeOver THEN null ELSE round(plan.remainingMSU, 4) END AS `剩余MSU`""",
    },

    # ── 8. 生产实绩 ──────────────────────────────────────────────────────
    {
        "name": "production_record",
        "keywords": ["生产实绩", "实际生产", "实际产量", "productionrecord", "生产记录", "完成率"],
        "label": "生产实绩",
        "cypher": """\
MATCH (rec:ProductionRecord)-[:PRODUCES]->(p:Product)
RETURN toString(rec.productionDate) AS `生产日期`,
       p.name                       AS `产品`,
       rec.actualQty                AS `实际箱数`,
       round(rec.actualMSU, 2)      AS `实际MSU`
ORDER BY rec.productionDate, p.name""",
    },

    # ── 9. 原料批次（RM）────────────────────────────────────────────────
    {
        "name": "raw_material",
        "keywords": ["原料", "物料", "rm批次", "raw material", "皂粒", "宝洁物料",
                     "材料效期", "原材料"],
        # 注：已将 "rm" 改为 "rm批次"，避免2字母误匹配英文句子中的 rm
        "label": "原料批次状态",
        "cypher": """\
MATCH (b:Batch)-[:BELONGS_TO_MATERIAL]->(m:Material)
WHERE b.sourceType = 'RM'
RETURN m.name AS `物料名称`,
       b.batchNo AS `批次`,
       b.releaseStatus AS `状态`,
       toString(b.productionDate) AS `生产日期`,
       toString(b.expiryDate)     AS `效期截止`,
       CASE WHEN b.expiryDate < date($snap) THEN '⚠️ 已过期'
            WHEN b.expiryDate < date($snap) + duration({days:90}) THEN '🟡 90天内到期'
            ELSE '✅ 正常' END AS `效期状态`
ORDER BY b.expiryDate""",
    },

    # ── 10. 规则列表 ─────────────────────────────────────────────────────
    {
        "name": "rules",
        "keywords": ["规则", "rule", "阈值", "threshold", "判断标准", "触发条件"],
        "label": "业务规则列表",
        "cypher": """\
MATCH (r:Rule)
RETURN r.ruleCode        AS `规则代码`,
       r.ruleName        AS `规则名称`,
       r.ruleCategory    AS `分类`,
       r.severityDefault AS `默认严重度`,
       r.phaseEnabledFrom AS `生效阶段`
ORDER BY r.ruleCategory, r.ruleCode""",
    },

    # ── 11. DDS 决策记录 ─────────────────────────────────────────────────
    {
        "name": "decisions",
        "keywords": ["决策", "decision", "dds", "会议决定", "action item",
                     "行动项", "跟踪"],
        "label": "DDS 决策记录",
        "cypher": """\
MATCH (m:DDSMeeting)-[:CAPTURES_DECISION]->(d:Decision)
OPTIONAL MATCH (d)-[:RESOLVES]->(exc:ExceptionCase)
OPTIONAL MATCH (d)-[:CREATES_ACTION_ITEM]->(a:ActionItem)
RETURN toString(m.meetingDate) AS `会议日期`,
       d.owner                  AS `负责人`,
       d.decisionType           AS `决策类型`,
       d.comment                AS `决策内容`,
       a.owner                  AS `行动责任人`,
       toString(a.dueDate)      AS `截止日期`
ORDER BY m.meetingDate DESC""",
    },

    # ── 12. 单批次详情（batch no 提取）──────────────────────────────────
    {
        "name": "batch_detail",
        "keywords": ["批次详情", "查批次", "批次信息", "这个批次", "批号"],
        "label": "批次详情",
        "cypher": """\
MATCH (b:Batch)
WHERE b.batchNo CONTAINS $entity OR b.batchNo = $entity
OPTIONAL MATCH (b)-[:BELONGS_TO_PRODUCT]->(p:Product)
OPTIONAL MATCH (b)-[:BELONGS_TO_MATERIAL]->(m:Material)
OPTIONAL MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b)
WHERE inv.snapshotDate = date($snap)
RETURN b.batchNo               AS `批次号`,
       coalesce(p.productCode, m.materialCode) AS `产品_物料代码`,
       coalesce(p.name, m.name) AS `产品_物料`,
       b.sourceType             AS `类型`,
       toString(b.productionDate) AS `生产日期`,
       toString(b.expiryDate)   AS `到期日期`,
       b.releaseStatus          AS `放行状态`,
       inv.qty                  AS `库存箱数`,
       inv.msu                  AS MSU""",
    },

    # ── 13. 库存总览 ─────────────────────────────────────────────────────
    {
        "name": "inventory_overview",
        "keywords": ["库存总览", "库存汇总", "总库存", "当前库存", "所有库存",
                     "库存情况", "inventory"],
        "label": "当前库存总览",
        "cypher": """\
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)
WHERE inv.snapshotDate = date($snap)
WITH b.sourceType AS srcType,
     count(b)     AS batchCnt,
     sum(inv.qty) AS totalQty,
     sum(inv.msu) AS totalMSU
RETURN srcType            AS `类型`,
       batchCnt           AS `批次数`,
       round(totalQty, 0) AS `总库存`,
       round(totalMSU, 2) AS `总MSU`
ORDER BY srcType""",
    },
]


# ── Helpers ───────────────────────────────────────────────────────────────────

# Regex to detect a batch number in the question
_BATCH_RE = re.compile(r'\b([0-9]{4}[A-Z0-9]{4,})\b')

def _extract_batch(text: str) -> str | None:
    m = _BATCH_RE.search(text.upper())
    return m.group(1) if m else None


def _match_intent(question: str) -> dict | None:
    q = question.lower()
    # 批次号优先：若问题含批次号格式，直接返回 batch_detail 意图
    if _extract_batch(question):
        for intent in INTENTS:
            if intent["name"] == "batch_detail":
                return intent
    # 最长关键词优先：遍历所有意图，取匹配到的最长关键词所属意图。
    # 这样短词（如"预警"2字）不会覆盖更具体的长词（如"库龄预警"4字），
    # 避免一个宽泛短词把大量问题错误路由到同一意图。
    best_intent: dict | None = None
    best_len: int = 0
    for intent in INTENTS:
        for kw in intent["keywords"]:
            kw_l = kw.lower()
            if kw_l in q and len(kw_l) > best_len:
                best_len = len(kw_l)
                best_intent = intent
    return best_intent


def _format_table(rows: list[dict]) -> str:
    if not rows:
        return "（无数据）"
    headers = list(rows[0].keys())
    lines = ["| " + " | ".join(str(h) for h in headers) + " |"]
    lines.append("|" + "|".join("---" for _ in headers) + "|")
    for row in rows:
        lines.append("| " + " | ".join(str(row.get(h, "")) for h in headers) + " |")
    return "\n".join(lines)


def _summarise(intent_name: str, rows: list[dict], label: str) -> str:
    if not rows:
        return f"**{label}**：当前图库中未找到匹配数据。"

    count = len(rows)

    if intent_name == "shelf_life_yellow":
        return (
            f"**{label}**\n"
            f"找到 {count} 个批次库龄在 61-89 天（黄色预警区间）。\n\n"
            + _format_table(rows)
        )
    if intent_name == "shelf_life_red":
        if count == 0:
            return "**库龄红色预警**：当前无批次超过 90 天，库龄状态健康。"
        return (
            f"**⚠️ {label}**\n"
            f"找到 {count} 个批次库龄已达 90 天（红色危险区间），需立即处理。\n\n"
            + _format_table(rows)
        )
    if intent_name == "exceptions":
        return (
            f"**{label}**\n"
            f"当前共 {count} 条未处理异常。\n\n"
            + _format_table(rows)
        )
    if intent_name == "msu":
        over = [r for r in rows if "超115" in str(r.get("MSU状态", ""))]
        summary = f"共 {count} 个 SKU，其中 {len(over)} 个超过 115 MSU 阈值。"
        return f"**{label}**\n{summary}\n\n" + _format_table(rows)
    if intent_name == "frozen":
        return (
            f"**{label}**\n"
            f"共 {count} 个冻结批次。\n\n"
            + _format_table(rows)
        )

    return f"**{label}**\n找到 {count} 条记录。\n\n" + _format_table(rows)


# ── 可选 LLM 路径 ────────────────────────────────────────────────────────────
# 通过环境变量配置，支持 OpenAI 及任何兼容 OpenAI 接口的大模型服务：
#
#   LLM_API_KEY   — 必填，你的 API Token（原 OPENAI_API_KEY）
#   LLM_BASE_URL  — 可选，自定义接口地址；不填则使用 OpenAI 官方地址
#   LLM_MODEL     — 可选，模型名称；不填默认 gpt-4o-mini
#
# 常见配置示例（在 PowerShell 中 export，或写入 .env 文件）：
#
#   ① OpenAI 官方：
#       $env:LLM_API_KEY = "sk-..."
#
#   ② 阿里云 DashScope（通义千问）：
#       $env:LLM_API_KEY  = "sk-xxxxxxxxxxxxxxxx"
#       $env:LLM_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
#       $env:LLM_MODEL    = "qwen-plus"
#
#   ③ Azure OpenAI：
#       $env:LLM_API_KEY  = "<azure-key>"
#       $env:LLM_BASE_URL = "https://<resource>.openai.azure.com/openai/deployments/<deploy>"
#       $env:LLM_MODEL    = "gpt-4o"
#
#   ④ 字节豆包（火山引擎）：
#       $env:LLM_API_KEY  = "Bearer ..."
#       $env:LLM_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
#       $env:LLM_MODEL    = "ep-xxxxxxxx"
#
#   ⑤ 本地 Ollama（无需 key）：
#       $env:LLM_API_KEY  = "ollama"
#       $env:LLM_BASE_URL = "http://localhost:11434/v1"
#       $env:LLM_MODEL    = "qwen2.5:7b"
#
# 兼容旧变量名：若未设置 LLM_API_KEY，自动回退读取 OPENAI_API_KEY
# 注意：不缓存为模块级常量，每次调用时动态读取，确保运行时设置的环境变量立即生效
def _get_llm_key() -> str | None:
    return os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")

def _get_llm_base_url() -> str | None:
    return os.getenv("LLM_BASE_URL")

def _get_llm_model() -> str:
    return os.getenv("LLM_MODEL", "gpt-4o-mini")

# 保留模块级变量供外部引用（兼容 health 端点的 import）
_OPENAI_KEY   = None   # 已废弃，勿直接使用；请用 _get_llm_key()
_LLM_BASE_URL = None   # 已废弃，勿直接使用；请用 _get_llm_base_url()
_LLM_MODEL    = "gpt-4o-mini"  # 已废弃，勿直接使用；请用 _get_llm_model()

# 内置 OWL Schema 上下文（备用，已被 semantic_layer.build_prompt 取代）
_OWL_CONTEXT = """\
Neo4j graph schema (OWL-aligned):
Nodes: Product(productCode,name,msuFactor), Material(materialCode,name,shelfLifeDays),
  Batch(batchNo,productionDate,expiryDate,releaseStatus,sourceType[FG|RM]),
  InventorySnapshot(snapshotId,snapshotDate,qty,msu,stockStatus),
  Rule(ruleCode,ruleName,ruleCategory,severityDefault),
  ExceptionCase(exceptionId,severity,status,triggerReason,createdAt),
  DailyPlan(planId,planDate,planQty,planMSU),
  ProductionRecord(productionRecordId,productionDate,actualQty,actualMSU),
  DDSMeeting(meetingId,meetingDate), Decision(decisionId,decisionType,owner,comment),
  ActionItem(actionItemId,owner,dueDate), Warehouse(warehouseCode,name),
  SourceFile(sourceFileId,fileName), CellEvidence(evidenceId,sheetName,cellAddress)
Relationships: BELONGS_TO_PRODUCT, BELONGS_TO_MATERIAL, FOR_BATCH, AT_LOCATION,
  TRIGGERED_BY, ABOUT, HAS_RISK_SIGNAL, DERIVED_FROM, HAS_EVIDENCE,
  PLANS_PRODUCT, PRODUCES, CONSUMES, CAPTURES_DECISION, RESOLVES, CREATES_ACTION_ITEM
Latest snapshot date: 2026-04-14. Today: {today}.
Write Cypher only. Use $snap for snapshot date, $today for today.
"""


async def _llm_cypher(question: str) -> tuple[str, str, str]:
    """使用配置的大模型（OpenAI 兼容接口）处理问题。
    模型自动判断问题类型：
    - 数据查询 → 生成 Cypher（返回 CYPHER: 前缀），失败时自我修正一次
    - 开放问题 → 直接用中文回答
    返回 (cypher, intent_label, direct_answer)：
    - 数据查询时：(cypher_str, "LLM 语义查询", "")
    - 开放问题时：("", "chat", answer_str)
    """
    try:
        import openai  # lazy import，未安装时不影响关键词路径
        from api.semantic_layer import build_prompt, validate_cypher

        # 每次调用时动态读取环境变量，确保 bat/PowerShell 设置立即生效
        llm_key      = _get_llm_key()
        llm_base_url = _get_llm_base_url()
        llm_model    = _get_llm_model()

        # 构建客户端：base_url=None 时使用 OpenAI 官方地址
        client_kwargs = {"api_key": llm_key}
        if llm_base_url:
            client_kwargs["base_url"] = llm_base_url
        client = openai.AsyncOpenAI(**client_kwargs)

        snap = await get_snapshot_date()
        schema_prompt = await build_prompt(today=TODAY, snap=snap)

        # ── 路由指令：让模型自己判断回答方式 ────────────────────────────────
        routing_prefix = (
            "你是 PCC ESS 供应链智能助手，请根据问题类型选择回答方式：\n"
            "1. 若是业务数据查询（库存、批次、生产计划、物料、质量异常、规则等）"
            "→ 仅返回一条 Neo4j Cypher 查询语句，以 \"CYPHER:\" 开头，不含任何解释。\n"
            "   示例：CYPHER: MATCH (b:Batch) RETURN b.batchNo LIMIT 10\n"
            "2. 若是通用/开放问题（功能介绍、AI模型说明、使用帮助、闲聊等）"
            "→ 直接用中文回答，不要生成 Cypher，不要加任何前缀。\n\n"
            "---\n"
        )
        system = routing_prefix + schema_prompt

        messages = [
            {"role": "system", "content": system},
            {"role": "user",   "content": question},
        ]

        async def _call():
            resp = await client.chat.completions.create(
                model=llm_model,
                messages=messages,
                temperature=0,
                max_tokens=500,
            )
            return resp.choices[0].message.content.strip()

        raw = await _call()

        # ── 判断是直接回答还是 Cypher ────────────────────────────────────────
        if raw.upper().startswith("CYPHER:"):
            # 提取 Cypher，去掉前缀和可能的代码块包裹
            cypher = raw[len("CYPHER:"):].strip()
            cypher = re.sub(r"^```[a-z]*\n?", "", cypher)
            cypher = re.sub(r"\n?```$", "", cypher).strip()

            # ── 自我修正：若 EXPLAIN 报错则把错误反馈给模型再生成一次 ────────
            ok, err = await validate_cypher(cypher)
            if not ok:
                messages.append({"role": "assistant", "content": raw})
                messages.append({
                    "role": "user",
                    "content": f"EXPLAIN failed: {err}\nRewrite the Cypher. Return only the corrected query with CYPHER: prefix.",
                })
                raw2 = await _call()
                cypher = raw2[len("CYPHER:"):].strip() if raw2.upper().startswith("CYPHER:") else raw2
                cypher = re.sub(r"^```[a-z]*\n?", "", cypher)
                cypher = re.sub(r"\n?```$", "", cypher).strip()
                ok, _ = await validate_cypher(cypher)

            label = "LLM 语义查询" + ("" if ok else "（未校验）")
            return cypher, label, ""
        else:
            # 开放问题，直接返回模型的回答
            return "", "chat", raw

    except Exception as exc:
        import logging
        logging.getLogger("ess.nl_router").error("LLM error: %s", exc, exc_info=True)
        return "", f"LLM error: {exc}", ""


# ── Main entry point ──────────────────────────────────────────────────────────
async def handle_query(question: str) -> dict:
    """
    自然语言查询总入口。执行流程：
    1. 提取批次号实体（正则）
    2. 动态读取最新快照日期
    3. 关键词意图匹配 → 执行预设 Cypher
    4. 若无命中且配置了 OPENAI_API_KEY → LLM Text2Cypher（语义层 + Self-correct）
    5. 均无结果 → 返回帮助提示
    """
    batch_entity = _extract_batch(question)   # 识别问题中的批次号，如 6025A66471
    snap = await get_snapshot_date()           # 获取最新快照日期（缓存 or Neo4j）
    params = {"snap": snap, "today": TODAY}
    if batch_entity:
        params["entity"] = batch_entity        # 批次查询时注入 $entity 参数

    intent = _match_intent(question)           # 关键词意图匹配

    # ── 关键词命中路径：执行预设 Cypher ──────────────────────────────────────
    if intent:
        cypher = intent["cypher"]
        try:
            rows = await run_cypher(cypher, params)
        except Exception as exc:
            return {
                "answer": f"Neo4j 查询失败：{exc}",
                "cypher": cypher,
                "intent": intent["name"],
                "data": [],
            }
        answer = _summarise(intent["name"], rows, intent["label"])
        return {
            "answer": answer,
            "cypher": cypher,
            "intent": intent["name"],
            "data": rows,
        }

    # ── LLM fallback path ─────────────────────────────────────────────────
    if _get_llm_key():
        cypher, label, direct_answer = await _llm_cypher(question)

        # 开放问题：模型直接回答，不走 Neo4j
        if direct_answer:
            return {"answer": direct_answer, "cypher": "", "intent": "chat", "data": []}

        # 数据查询：执行生成的 Cypher
        if cypher:
            try:
                rows = await run_cypher(cypher, params)
            except Exception as exc:
                return {
                    "answer": f"LLM 生成的查询执行失败：{exc}\n\nCypher:\n```\n{cypher}\n```",
                    "cypher": cypher,
                    "intent": "llm",
                    "data": [],
                }
            answer = f"**{label}**\n找到 {len(rows)} 条记录。\n\n" + _format_table(rows)
            return {"answer": answer, "cypher": cypher, "intent": "llm", "data": rows}

    # ── No match ──────────────────────────────────────────────────────────
    hints = (
        "**ESS Agent 支持以下查询类型，请尝试：**\n\n"
        "- `库龄预警` — 黄色/红色批次\n"
        "- `MSU 汇总` — 各 SKU 折算库存\n"
        "- `冻结批次` — 当前 Frozen 状态\n"
        "- `未处理异常` — Open ExceptionCase\n"
        "- `生产计划` — DailyPlan 列表\n"
        "- `原料批次` — RM 效期状态\n"
        "- `规则列表` — 所有 Rule 节点\n"
        "- `批次 6025A66471` — 单批次详情\n"
        "- `DDS 决策` — 会议决策记录\n"
        "- `库存总览` — FG/RM 库存汇总\n\n"
        "（设置 LLM_API_KEY 环境变量可启用**自由语言查询**：\n"
        "系统会自动读取图谱 Schema + 业务词汇表生成 Cypher，\n"
        "如 \"哪些产品的 RM 库存低于安全库存？\" / \"按工厂统计未处理异常数\"）"
    )
    return {"answer": hints, "cypher": "", "intent": "help", "data": []}

