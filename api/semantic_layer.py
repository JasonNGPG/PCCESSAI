"""
语义层 — 为 PCC ESS Agent 的 Text2Cypher 功能提供三类支撑：
  1. live_schema()  — 实时内省 Neo4j 标签/属性/关系，生成图谱 Schema 摘要
  2. GLOSSARY       — 中英文同义词表 + 业务定义（向 LLM 解释领域术语）
  3. build_prompt() — 组装完整的 LLM System Prompt，供 _llm_cypher() 调用

Text2Cypher 流程：
  用户问题 → _llm_cypher(question) → build_prompt() → OpenAI gpt-4o-mini
  → 生成 Cypher → validate_cypher() EXPLAIN 校验 → 执行 → 返回结果
"""

from __future__ import annotations

import asyncio
from typing import Any

# ── 业务术语表（同义词 + 衍生概念） ────────────────────────────────────────────────
# 每条条目包含：
#   term       — 规范化标识符
#   aliases    — 用户可能输入的中文/英文/缩写（大小写不敏感）
#   definition — 对应的 Cypher 片段或业务规则说明
#   applies_to — 适用的图谱节点/关系范围
# LLM 会读取此表，将用户术语映射为正确的 Cypher 表达式，避免幻觉。
GLOSSARY: list[dict] = [
    {
        "term": "RED_AGING",
        "aliases": ["红色", "RED", "高危", "报废风险", "超期", "≥90天", "90天以上"],
        "definition": "duration.inDays(b.productionDate, inv.snapshotDate).days >= 90",
        "applies_to": "Batch b + InventorySnapshot inv",
    },
    {
        "term": "YELLOW_AGING",
        "aliases": ["黄色", "YELLOW", "预警", "快到期", "61-89天"],
        "definition": "61 <= duration.inDays(b.productionDate, inv.snapshotDate).days < 90",
        "applies_to": "Batch b + InventorySnapshot inv",
    },
    {
        "term": "GREEN_AGING",
        "aliases": ["绿色", "GREEN", "健康", "≤60天"],
        "definition": "duration.inDays(b.productionDate, inv.snapshotDate).days <= 60",
        "applies_to": "Batch b + InventorySnapshot inv",
    },
    {
        "term": "FROZEN",
        "aliases": ["冻结", "frozen", "破箱", "扣押", "hold"],
        "definition": "b.releaseStatus IN ['Frozen', 'Hold', 'Broken']",
        "applies_to": "Batch b",
    },
    {
        "term": "HIGH_RISK",
        "aliases": ["高风险", "high risk", "紧急处理", "严重"],
        "definition": "RED_AGING OR FROZEN OR (exc.severity = 'High' AND exc.status = 'Open')",
        "applies_to": "Batch b + optional ExceptionCase exc",
    },
    {
        "term": "MSU",
        "aliases": ["MSU", "折算库存", "标准单位", "msu"],
        "definition": "inv.msu (already pre-computed = inv.qty * p.msuFactor)",
        "applies_to": "InventorySnapshot inv",
    },
    {
        "term": "SAFETY_STOCK_LOW",
        "aliases": ["安全库存不足", "低于安全库存", "safety stock", "safety_stock"],
        "definition": "inv.msu < coalesce(p.safetyStockMSU, 0)",
        "applies_to": "InventorySnapshot inv + Product p",
    },
    {
        "term": "OPEN_EXCEPTION",
        "aliases": ["未处理异常", "open", "未关闭", "activeexception"],
        "definition": "exc.status = 'Open'",
        "applies_to": "ExceptionCase exc",
    },
    {
        "term": "SNAPSHOT_LATEST",
        "aliases": ["最新库存", "当前库存", "latest snapshot", "今天"],
        "definition": "inv.snapshotDate = date($snap)  — $snap = 2026-04-14",
        "applies_to": "InventorySnapshot inv",
    },
    {
        "term": "FG",
        "aliases": ["成品", "finished goods", "FG", "产成品"],
        "definition": "b.sourceType = 'FG'",
        "applies_to": "Batch b",
    },
    {
        "term": "RM",
        "aliases": ["原料", "raw material", "RM", "原材料"],
        "definition": "b.sourceType = 'RM'",
        "applies_to": "Batch b",
    },
    {
        "term": "PLAN_ATTAINMENT",
        "aliases": ["计划达成", "plan vs actual", "达成率", "attainment"],
        "definition": "pr.actualMSU / dp.planMSU  (ProductionRecord vs DailyPlan)",
        "applies_to": "DailyPlan dp + ProductionRecord pr",
    },
]


# ── 实时 Schema 内省 ────────────────────────────────────────────────────────────
_cached_schema: dict | None = None  # 进程内缓存，避免每次调用都查询 Neo4j


async def live_schema(force: bool = False) -> dict:
    """
    内省 Neo4j 图谱，生成紧凑的 Schema 摘要（节点标签+属性+数量、关系类型）。
    结果缓存于 _cached_schema；force=True 时强制刷新（如 Schema 变更后调用）。
    Neo4j 不可达时返回空结构，不抛出异常（LLM 会使用 OWL 备用上下文）。
    """
    global _cached_schema
    if _cached_schema and not force:
        return _cached_schema

    from api.nl_router import run_cypher  # avoid circular

    try:
        labels = await run_cypher(
            "MATCH (n) "
            "WITH labels(n)[0] AS lbl, keys(n) AS ks, n "
            "WHERE lbl IS NOT NULL "
            "WITH lbl, collect(DISTINCT ks) AS keyLists, count(n) AS cnt "
            "WITH lbl, reduce(acc = [], kl IN keyLists | acc + kl) AS allKeys, cnt "
            "UNWIND allKeys AS k "
            "WITH lbl, cnt, collect(DISTINCT k) AS props "
            "RETURN lbl, props, cnt ORDER BY cnt DESC"
        )
        rels = await run_cypher(
            "MATCH (a)-[r]->(b) "
            "WITH labels(a)[0] AS fromL, type(r) AS rel, labels(b)[0] AS toL, count(*) AS c "
            "RETURN fromL, rel, toL, c ORDER BY c DESC"
        )

        _cached_schema = {
            "labels": labels,   # [{lbl, props, cnt}]
            "rels":   rels,     # [{fromL, rel, toL, c}]
        }
        return _cached_schema

    except Exception:
        # Neo4j 不可达时返回空结构，LLM 将使用 _OWL_CONTEXT 备用 Schema
        return {"labels": [], "rels": []}


def _format_schema(schema: dict) -> str:
    """
    将 live_schema() 返回的结构化字典格式化为可读的纯文本，
    注入 LLM System Prompt 的 LIVE SCHEMA 段落。
    每个节点标签显示前 10 个属性（避免 prompt 过长）。
    """
    node_lines = []
    for row in schema["labels"]:
        props = ", ".join(row["props"][:10])
        node_lines.append(f"  ({row['lbl']} ×{row['cnt']}) {{{props}}}")

    rel_lines = []
    for row in schema["rels"]:
        rel_lines.append(f"  ({row['fromL']})-[:{row['rel']} ×{row['c']}]->({row['toL']})")

    return "NODE LABELS:\n" + "\n".join(node_lines) + "\n\nRELATIONSHIPS:\n" + "\n".join(rel_lines)


def _format_glossary() -> str:
    """
    将 GLOSSARY 列表格式化为项目符号文本，
    注入 LLM System Prompt 的 BUSINESS GLOSSARY 段落。
    """
    lines = []
    for g in GLOSSARY:
        aliases = " / ".join(g["aliases"])
        lines.append(f"  • {g['term']} ({aliases}):\n      {g['definition']}\n      scope: {g['applies_to']}")
    return "\n".join(lines)


async def build_prompt(today: str, snap: str) -> str:
    """
    组装 Text2Cypher LLM 的 System Prompt，包含：
    - 角色描述与行为规则（7 条约束，防止幻觉/无效 Cypher）
    - 实时 LIVE SCHEMA（从 Neo4j 内省，确保标签/属性准确）
    - BUSINESS GLOSSARY（中文术语 → Cypher 片段映射）
    - Few-shot EXAMPLES（2 个示例引导输出格式）
    today: 今日日期（ISO，服务启动时确定）
    snap:  最新快照日期（动态读取，用于 $snap 参数）
    """
    schema = await live_schema()
    # Neo4j 不可达时 schema 为空，使用 nl_router 中的 OWL 备用 Schema 文本
    if schema["labels"]:
        schema_text = _format_schema(schema)
    else:
        from api.nl_router import _OWL_CONTEXT
        schema_text = _OWL_CONTEXT.format(today=today)

    return f"""\
You are a Cypher query generator for a Neo4j graph backing PCC ESS Agent
(product supply-chain exception & shelf-life monitoring).

RULES:
1. Return ONLY a valid Cypher query — no markdown, no commentary, no explanation.
2. Always parameterise dates: use $snap (={snap}) and $today (={today}).
3. Always include a RETURN clause with descriptive column aliases (Chinese OK).
4. Add ORDER BY and LIMIT 50 for any exploratory query.
5. Use coalesce() when a property may be null.
6. When a user term matches a BUSINESS GLOSSARY entry, expand it to the Cypher fragment.
7. Never invent labels, relationships, or property names that aren't in the SCHEMA.

LIVE SCHEMA (introspected from Neo4j):
{schema_text}

BUSINESS GLOSSARY (synonyms → semantics):
{_format_glossary()}

EXAMPLES:
  Q: "哪些 FG 批次库龄超过60天？"
  A: MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
     WHERE inv.snapshotDate = date($snap) AND b.sourceType = 'FG'
     WITH p, b, duration.inDays(b.productionDate, inv.snapshotDate).days AS ageDays
     WHERE ageDays > 60
     RETURN p.name AS `产品`, b.batchNo AS `批次`, ageDays AS `库龄天数`
     ORDER BY ageDays DESC LIMIT 50

  Q: "每个产品线有多少未处理异常？"
  A: MATCH (exc:ExceptionCase)-[:ABOUT]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
     WHERE exc.status = 'Open'
     RETURN p.name AS `产品`, count(exc) AS `未处理异常数`
     ORDER BY 未处理异常数 DESC LIMIT 50
"""


async def validate_cypher(cypher: str) -> tuple[bool, str]:
    """
    通过 EXPLAIN 预执行校验 Cypher 语法与 Schema 引用，不实际执行查询。
    返回 (True, "") 表示有效；(False, error_str) 表示无效（error_str 含 Neo4j 错误信息）。
    """
    from api.nl_router import run_cypher
    try:
        await run_cypher(f"EXPLAIN {cypher}")
        return True, ""
    except Exception as exc:
        return False, str(exc)

