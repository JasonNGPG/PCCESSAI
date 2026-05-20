"""
PCC ESS Agent – FastAPI Backend
Serves the frontend static files + provides /api/query endpoint.

Start:  uvicorn api.app:app --reload --port 80
Then open:  http://localhost:80
"""

import os
from contextlib import asynccontextmanager
from pathlib import Path

# ── 最优先加载 .env 文件（项目根目录），让所有环境变量在模块导入前就位 ────────────
_env_file = Path(__file__).parent.parent / ".env"
if _env_file.exists():
    for _line in _env_file.read_text(encoding="utf-8").splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from api.nl_router import handle_query
from api.dashboard import get_dashboard
from api.scheduler import start_scheduler, stop_scheduler, last_run_info
from api.excel_importer import scan_and_import, load_state


# ── 应用生命周期管理 ──────────────────────────────────────────────────────────
# FastAPI lifespan：服务启动时启动定时调度器，服务停止时优雅关闭
@asynccontextmanager
async def lifespan(_app: FastAPI):
    start_scheduler()   # 启动 APScheduler，注册每日 13:00 导入任务
    yield               # 服务正常运行期间在此挂起
    stop_scheduler()    # 服务关闭时停止调度器，避免孤立线程


# ── App 实例 ──────────────────────────────────────────────────────────────────
# lifespan 参数将调度器生命周期绑定到 FastAPI 启动/关闭事件
app = FastAPI(title="PCC ESS Agent API", version="0.2.0", lifespan=lifespan,
              default_response_class=JSONResponse)

# 统一所有 JSON 响应加 charset=utf-8，防止浏览器以 latin-1 解析中文
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

class Utf8JsonMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        ct = response.headers.get("content-type", "")
        if "application/json" in ct and "charset" not in ct:
            response.headers["content-type"] = "application/json; charset=utf-8"
        return response

app.add_middleware(Utf8JsonMiddleware)

# 允许所有来源跨域（开发环境；生产环境应收紧 allow_origins）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── 请求/响应数据模型 ──────────────────────────────────────────────────────────
class QueryRequest(BaseModel):
    question: str   # 用户输入的自然语言问题（中英文均可）


class QueryResponse(BaseModel):
    answer: str         # 格式化后的中文回答
    cypher: str = ""    # 实际执行的 Cypher 语句（供调试用）
    intent: str = ""    # 命中的意图名称（如 shelf_life_red / llm）
    data: list = []     # 原始行数据（可用于前端二次渲染）


# ── API 路由定义 ───────────────────────────────────────────────────────────────

@app.post("/api/query", response_model=QueryResponse)
async def query_endpoint(req: QueryRequest):
    """
    自然语言问答入口。
    处理流程：关键词意图匹配 → 批次实体提取 → Cypher 执行 → 结果格式化。
    若设置 OPENAI_API_KEY，未命中关键词时自动降级到 LLM Text2Cypher。
    """
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    result = await handle_query(req.question.strip())
    return result


@app.get("/api/health")
def health():
    """健康探针，供 start_ess_agent.bat 启动检测和监控系统使用。"""
    from api.nl_router import _get_llm_key, _get_llm_base_url, _get_llm_model
    key = _get_llm_key()
    return {
        "status": "ok",
        "service": "PCC ESS Agent API",
        "llm_enabled": bool(key),
        "llm_key_preview": (key[:16] + "...") if key else None,
        "llm_base_url": _get_llm_base_url(),
        "llm_model": _get_llm_model(),
    }


@app.get("/api/import/status")
async def import_status():
    """
    返回最近一次 Excel 导入的状态信息，包括：
    - 各供应商最新导入日期和行数（来自 import_state.json）
    - 定时任务上次执行时间和结果
    - 监控目录路径和定时计划说明
    - snap_current：当前快照是否为今日（用于前端提示）
    """
    from datetime import date, timedelta
    state = load_state()
    today_snap = date.today().isoformat()
    current_snap = max(
        (date.fromisoformat(v["last_imported_date"]) + timedelta(days=1)
         for v in state.values() if isinstance(v, dict) and "last_imported_date" in v),
        default=None,
    )
    snap_ok = current_snap is not None and current_snap.isoformat() == today_snap
    return {
        "files": state,
        "last_run": last_run_info(),
        "watch_dir": os.environ.get("WATCH_DIR", r"C:\PCCESS\ESSmail"),
        "schedule": "daily 13:00 Asia/Shanghai",
        "snap_date": current_snap.isoformat() if current_snap else None,
        "snap_current": snap_ok,
        "snap_warning": None if snap_ok else (
            f"当前快照 {current_snap} 不是今日（{today_snap}），请确认已收到最新库存表。"
            if current_snap else "尚无快照，请导入库存表。"
        ),
    }


@app.post("/api/import/run")
async def import_run(force: bool = False):
    """
    手动触发 Excel 扫描导入（无需等待 13:00 定时任务）。
    force=true：忽略已处理记录，强制重新导入当前最新文件。
    force=false（默认）：跳过今天已导入的文件。
    """
    return await scan_and_import(force=force)


@app.get("/api/overflow")
async def overflow_forecast():
    """
    计算按当前排产计划是否会超过 130 MSU 爆仓阈值。
    返回：overflow(bool), overflowAt, productName, productCode, planMSU,
           currentMSU, plannedShipmentMSU, baseMSU, projectedMSU, message
    """
    from api.excel_importer import compute_overflow_forecast
    return await compute_overflow_forecast()


@app.get("/api/semantic")
async def semantic_endpoint():
    """
    语义层预览接口，返回：
    - 实时 Neo4j Schema（标签/属性/关系/实例数）
    - 业务词汇表 GLOSSARY（中英同义词 → Cypher 片段）
    - 组装后的 LLM system prompt 示例
    用于调试 Text2Cypher 的上下文质量。
    """
    from api.semantic_layer import live_schema, GLOSSARY, build_prompt
    from api.nl_router import get_snapshot_date, TODAY
    schema = await live_schema(force=True)   # force=True 强制刷新缓存
    snap = await get_snapshot_date()         # 动态读取最新快照日期
    prompt = await build_prompt(today=TODAY, snap=snap)
    return {
        "schema": schema,
        "glossary": GLOSSARY,
        "sample_prompt": prompt,
        "openai_enabled": bool(os.getenv("OPENAI_API_KEY")),  # 告知前端 LLM 是否可用
    }


@app.get("/api/dashboard")
async def dashboard_endpoint():
    """
    仪表盘数据聚合接口，一次返回所有面板所需数据：
    snapshot_date / overview / daily / dds / cycle / graph / alerts
    前端 script.js 每 60 秒调用一次，驱动所有 data-live 绑定元素刷新。
    """
    return await get_dashboard()


@app.get("/api/graph")
async def graph_endpoint(
    limit: int = 300,
    label: str | None = None,
    mode: str = "schema",
):
    """Return nodes + edges for the live relationship canvas.

    Query params:
      mode  — 'schema' (default, one node per label) or 'data' (actual instances)
      limit — max edges (default 300, data mode only)
      label — optional node-type filter (data mode only)

    Schema 模式：每种节点类型一个气泡，相当于 CALL db.schema.visualization()
    Data 模式：真实实例节点和关系，支持按标签筛选，最多 limit 条边
    """
    from api.nl_router import run_cypher

    # ── Schema 视图：每种标签一个气泡，包含属性和边汇总 ──────────────────────
    if mode == "schema":
        # 查询每类节点的实例数量
        label_rows = await run_cypher(
            "MATCH (n) WITH labels(n)[0] AS lbl, count(*) AS c "
            "WHERE lbl IS NOT NULL RETURN lbl, c ORDER BY c DESC"
        )
        # 查询所有关系类型及数量
        rel_rows = await run_cypher(
            "MATCH (a)-[r]->(b) "
            "WITH labels(a)[0] AS fromL, type(r) AS rel, labels(b)[0] AS toL, count(*) AS c "
            "RETURN fromL, rel, toL, c ORDER BY c DESC"
        )
        # 每个标签的属性键（最多取 8 个，用于节点浮窗展示）
        prop_rows = await run_cypher(
            "MATCH (n) WITH labels(n)[0] AS lbl, keys(n) AS ks "
            "UNWIND ks AS k "
            "WITH lbl, k, count(*) AS c "
            "RETURN lbl, collect(k)[..8] AS keys ORDER BY lbl"
        )
        prop_map = {r["lbl"]: r["keys"] for r in prop_rows}
        # 构建每个标签的出边/入边摘要（用于 Schema 模式节点浮窗）
        rel_from: dict[str, list[str]] = {}
        rel_to: dict[str, list[str]] = {}
        for r in rel_rows:
            rel_from.setdefault(r["fromL"], []).append(f"-[:{r['rel']}]->{r['toL']} ({r['c']})")
            rel_to.setdefault(r["toL"], []).append(f"{r['fromL']}-[:{r['rel']}]-> ({r['c']})")
        # 组装前端 vis-network 需要的 nodes 格式
        nodes = [
            {
                "id": r["lbl"],
                "label": f"{r['lbl']}\n({r['c']})",
                "group": r["lbl"],
                "title": f"{r['lbl']} — {r['c']} 个实例",
                "value": r["c"],                 # value 控制气泡大小
                "props": {
                    "实例数量": r["c"],
                    "属性字段": ", ".join(prop_map.get(r["lbl"], [])) or "—",
                    "出边": "; ".join(rel_from.get(r["lbl"], [])) or "—",
                    "入边": "; ".join(rel_to.get(r["lbl"], [])) or "—",
                },
            }
            for r in label_rows
        ]
        # 组装前端 vis-network 需要的 edges 格式
        edges = [
            {
                "from": r["fromL"],
                "to": r["toL"],
                "label": f"{r['rel']}",
                "title": f"{r['fromL']} -[:{r['rel']}]-> {r['toL']} · {r['c']} 条",
                "value": r["c"],                 # value 控制边的粗细
            }
            for r in rel_rows
        ]
        return {"mode": "schema", "nodes": nodes, "edges": edges, "total_edges": len(edges)}

    # ── Data 视图：实际实例节点和关系 ────────────────────────────────────────
    # coalesce 表达式：按优先级取节点的"人类可读"名称
    name_coalesce = """coalesce(%s.name, %s.productCode, %s.materialCode, %s.batchNo,
       %s.ruleCode, %s.exceptionId, %s.snapshotId, %s.decisionId,
       %s.actionItemId, %s.meetingId, %s.sourceFileId,
       %s.plantCode, %s.warehouseCode, %s.lineCode,
       %s.productionRecordId, %s.planId,
       toString(id(%s)))"""
    fromN = name_coalesce % (("a",) * 17)
    toN   = name_coalesce % (("b",) * 17)

    if label:
        # 按标签筛选：仅返回含指定标签的节点及其关系
        cypher = f"""
MATCH (a)-[r]->(b)
WHERE $lbl IN labels(a) OR $lbl IN labels(b)
WITH a, r, b LIMIT $limit
RETURN id(a) AS fromId, labels(a)[0] AS fromLabel, {fromN} AS fromName, properties(a) AS fromProps,
       type(r) AS rel,
       id(b) AS toId, labels(b)[0] AS toLabel, {toN} AS toName, properties(b) AS toProps
"""
        rows = await run_cypher(cypher, {"limit": limit, "lbl": label})
    else:
        # 全图：返回最多 limit 条边（默认 300，避免浏览器卡顿）
        cypher = f"""
MATCH (a)-[r]->(b)
WITH a, r, b LIMIT $limit
RETURN id(a) AS fromId, labels(a)[0] AS fromLabel, {fromN} AS fromName, properties(a) AS fromProps,
       type(r) AS rel,
       id(b) AS toId, labels(b)[0] AS toLabel, {toN} AS toName, properties(b) AS toProps
"""
        rows = await run_cypher(cypher, {"limit": limit})

    # 去重合并节点（同一 id 可能出现在多条边的 from/to 中）
    nodes: dict[int, dict] = {}
    edges: list[dict] = []
    for r in rows:
        for side in ("from", "to"):
            nid = r[f"{side}Id"]
            if nid not in nodes:
                nodes[nid] = {
                    "id": nid,
                    "label": r[f"{side}Name"] or "",
                    "group": r[f"{side}Label"] or "Unknown",
                    "title": f"{r[f'{side}Label']}: {r[f'{side}Name']}",
                    "props": r[f"{side}Props"] or {},   # 点击节点时浮窗展示的完整属性
                }
        edges.append({"from": r["fromId"], "to": r["toId"], "label": r["rel"]})

    return {"mode": "data", "nodes": list(nodes.values()), "edges": edges, "total_edges": len(edges)}


# ── 静态前端挂载（必须在所有 API 路由注册完毕后执行）─────────────────────────────
# 将 ESS UX 目录挂载到根路径，未命中 API 路由的请求交给静态文件处理
_frontend = Path(__file__).parent.parent / "ESS UX v0.1" / "ESS UX v0.0"
if _frontend.exists():
    app.mount("/", StaticFiles(directory=str(_frontend), html=True), name="frontend")
