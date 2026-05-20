# PCC ESS Agent — 产品说明书 v1.1

> 基于 OWL 本体 + Neo4j 图数据库 + FastAPI + 自然语言语义层 的供应链例外处置决策支持系统  
> 数据接入：Power Automate（Outlook 邮件附件自动化）→ Neo4j 实时图谱  
> 文档日期：2026-05-15 · 版本：v1.1（新增排产计划导入 + 爆仓预警 + 导入架构重构）

---

## 目录

1. [使用指南](#1-使用指南)
2. [端到端数据架构](#2-端到端数据架构)
3. [各模块文件及连接方式 · 可配置部分](#3-各模块文件及连接方式可配置部分)
4. [排产推演模块](#4-排产推演模块)

---

## 变更历史

| 版本 | 日期 | 变更内容 |
|---|---|---|
| v1.0 | 2026-05-09 | 首版：基础架构、FG/RM 导入、13 意图、图谱可视化、DDS |
| **v1.1** | **2026-05-15** | **新增排产计划导入（DailyPlan）、计划发货导入（ShipmentPlan）、130 MSU 爆仓预警（/api/overflow）、导入架构重构（wipe-before-import）、Excel 只读保护、定时任务调整为 13:00** |

---

## 1. 使用指南

### 1.1 启动系统

**前置条件**（一次性）
- Neo4j Desktop 2 已安装 Neo4j Enterprise 2026.01.4 实例
- 实例运行中，账号 `neo4j` / `<YOUR_PASSWORD>`，端口 `bolt://localhost:7687`
- `real_data.cypher` 已导入（98 Batch / 52 Material / 22 Product …）
- Python 3.14 虚拟环境位于 `.venv/`，已安装 `fastapi uvicorn[standard] neo4j`

**日常启动**

双击 `start_ess_agent.bat`，脚本自动完成以下步骤：

1. 激活 Python 虚拟环境
2. 后台启动 uvicorn（日志写入 `uvicorn.log`）
3. 每秒轮询 `/api/health`，最多等待 **15 秒**
4. **启动成功** → 自动在默认浏览器打开 `http://localhost`，无需手动输入地址
5. **启动失败** → 弹出 Windows 错误对话框，显示 `uvicorn.log` 最后一行错误内容（如端口占用、Neo4j 未启动、依赖缺失等）；完整日志保存在 `C:\PCCESS\uvicorn.log`

> **前提**：必须先在 Neo4j Desktop 中将数据库 Start，否则后端会因连接 `bolt://localhost:7687` 超时而触发失败弹窗。

### 1.2 页面导航

左侧导航栏 8 个页面：

| 页面 | 内容 | 数据来源 |
|---|---|---|
| **Overview** | 产品简介 + 全局统计（批次总数、产品 SKU、激活异常） | `/api/dashboard` |
| **Monthly** | 月度发货计划 vs 执行、产品线 MSU 占比 | Neo4j 聚合 |
| **Weekly** | 周度计划滚动、关键风险汇总 | Neo4j 聚合 |
| **Daily** | 库龄红/黄/绿/冻结四色卡 + Open Exception 表 + Top 5 库龄榜 | Neo4j 实时 |
| **DDS** | 会议次数 / 决策数 / ActionItem + 近期决策日志 | Neo4j 实时 |
| **Cycle Count** | 盘点计划 / 差异 / 调查状态 | Neo4j 实时 |
| **Knowledge Graph** | 本体 Schema 视图（默认）+ 数据实例视图（可切换），19 色分类 + 节点浮窗 | `/api/graph?mode=schema\|data` |
| **Copilot** | 自然语言问答，支持 13 预设意图 + LLM 自由查询 | `/api/query` |

### 1.3 查询方式

**A. 预设意图**（关键词匹配，0 延迟）

| 说出 | 返回 |
|---|---|
| `库龄预警` / `红色预警` / `RED` | ≥90 天批次列表 |
| `黄色预警` / `61-89天` | 61–89 天批次 |
| `冻结批次` / `Frozen` | releaseStatus=Frozen |
| `未处理异常` / `Open` | `ExceptionCase.status='Open'` |
| `MSU 汇总` | 各 SKU 折算库存 |
| `生产计划` | `DailyPlan` 近期 |
| `生产记录` / `实际产量` | `ProductionRecord` |
| `原料批次` / `RM` | `sourceType='RM'` |
| `规则列表` | 所有 `Rule` 节点 |
| `DDS 决策` | `Decision` + `ActionItem` |
| `批次 6025A66471` | 单批次完整画像 |
| `库存总览` | FG/RM 总量 |

**B. 自由语言**（语义层 + LLM，需 `OPENAI_API_KEY`）

任意未设计的问题都会经过 **Schema introspection + Glossary + Self-correcting EXPLAIN** 自动生成 Cypher：

- "哪些产品的 RM 库存低于安全库存？"
- "按工厂统计未处理异常数"
- "最近 7 天有 Decision 但没有 ActionItem 的会议"
- "库龄黄色预警且冻结状态的批次"

启用方法（PowerShell）：
```powershell
$env:OPENAI_API_KEY = "sk-..."
# 重新运行 start_ess_agent.bat
```

### 1.4 预警机制

- **Overview / Daily 顶部浮窗**：实时 Top 预警（RED 批次、高严重 Open Exception、冻结）
- **点击 ×**：该条预警本会话内不再弹出（`sessionStorage`），60 秒后台刷新也不会重弹
- **Daily 页面预警网格**：完整列表，不受关闭影响
- **自动刷新**：每 60 秒后台拉取 `/api/dashboard`，数据与预警同步更新
- **数据快照徽章**：顶栏显示最新快照日期，告诉用户数据时效

### 1.5 知识图谱交互

- **默认 Schema 视图**：每种节点类型一个气泡（大小 = 实例数），关系类型一条线（粗细 = 数量），等同于 Neo4j `CALL db.schema.visualization()`
- **切换 Data 视图**：300 条真实关系 + 实例节点，支持按标签筛选
- **点击任一节点**：右侧浮窗显示
  - Schema 模式：实例数 / 属性字段 / 出边 / 入边
  - Data 模式：该节点全部真实属性（batchNo、productionDate…）
- **颜色图例**：Batch 绿 / Product 蓝 / Material 紫 / ExceptionCase 红 / 共 19 类

### 1.6 数据自动接入流程

每日一次，系统自动从供应商邮件到 Neo4j 完成全流程，无需手工操作：

**步骤一：供应商发送**
- 供应商每日通过 Outlook 发送库存表 Excel 附件
- 文件命名规则：`[供应商名] 宝洁产品出入库存表YYYY.M.D.xlsx`

**步骤二：Power Automate 自动下载**
- Outlook 触发器：收到含特定关键词主题/发件人邮件时触发
- 动作：将附件保存至 `ESSmail\`
- 重复文件自动带 `(2)` 后缀

**步骤三：ESS Agent 自动导入（每日 13:00）**
- APScheduler 定时任务（`api/scheduler.py`）触发 `scan_and_import()`
- 自动选取最新日期文件，跳过已处理文件
- 预读所有文件到内存 → 全部成功才执行 wipe → 写入（任何预读失败则 ABORT，数据库不变）
- 解析成品（FG）+ 皂粒（RM）+ 月份表（计划发货）三类数据
- 同时扫描同目录的每日数据汇总表，解析宝洁线/二线/裹膜三条产线排产计划
- 每次导入前先清空全部运营数据节点（wipe-before-import 架构，替代旧版幂等 MERGE）

---

## 2. 端到端数据架构

### 2.1 完整数据链路

```
┌──────────────────────────────────────────────────────────────────┐
│  LAYER 0 — 数据来源                                               │
│                                                                  │
│  供应商 Outlook邮件                                               │
│  └─ 附件①：[供应商]宝洁产品出入库存表YYYY.M.D.xlsx                 │
│       ├─ Sheet: 成品  (FG批次 · qty · MSU · 库龄 · 状态)          │
│       ├─ Sheet: 皂粒  (RM批次 · qtyMT · 可生产箱数 · 到期)         │
│       └─ Sheet: 5月   (月度汇总，T列=计划发货箱数，C列=SU系数)      │
│  └─ 附件②：YYYY年M月宝洁每日数据汇总表.xlsx（同目录存放）           │
│       ├─ Sheet: 宝洁线生产计划 (planTime/productCode/planMSU…)     │
│       ├─ Sheet: 二线生产计划   (同上)                              │
│       └─ Sheet: 裹膜生产计划   (同上)                              │
└──────────────────────────┬───────────────────────────────────────┘
                           │ Power Automate（Outlook触发 → 保存文件）
                           ▼
┌──────────────────────────────────────────────────────────────────┐
│  LAYER 1 — 本地文件落地                                           │
│  ESSmail\                                                        │
│  └─ 文件名携带日期，自动去重，保留最新版本                           │
└──────────────────────────┬───────────────────────────────────────┘
                           │ APScheduler 每日13:00 / 手动 POST /api/import/run
                           ▼
┌──────────────────────────────────────────────────────────────────┐
│  LAYER 2 — ETL解析层 (api/excel_importer.py)                     │
│                                                                  │
│  ① 文件选择                                                       │
│     正则提取文件名日期 → 每供应商取最大日期文件                      │
│     对比 import_state.json → 跳过已处理                           │
│                                                                  │
│  ② 预读保护（v1.1 新增）                                           │
│     所有文件以 read_only=True + data_only=True 打开               │
│     全部预读成功 → 执行 wipe → 写入                                │
│     任何文件预读失败 → ABORT，数据库不变                            │
│                                                                  │
│  ③ wipe_operational_data()（v1.1 新增）                           │
│     清空：Batch / InventorySnapshot / ExceptionCase{auto}        │
│           DailyPlan / WeeklyPlan / ShipmentPlan                  │
│     保留：Product / Material / Rule / DDSMeeting 等主数据          │
│                                                                  │
│  ④ 成品解析（成品 sheet，跳过汇总行）                               │
│     A:描述→Product.name  C:编码→Product.productCode               │
│     D:MSU系数[隐藏]→Product.msuFactor                             │
│     E:物料编码[隐藏]→Product.materialCode                          │
│     F:批次→Batch.batchNo  G:qty  J:msu  K:释放状态                │
│     M:生产日期  N:库龄天数  O:截止日期                              │
│     → MERGE Product + CREATE Batch + CREATE InventorySnapshot    │
│                                                                  │
│  ⑤ 皂粒解析（皂粒 sheet，A列库存分类向下继承）                       │
│     B:描述→Material.name  E:物料编码→Material.materialCode         │
│     F:批次→Batch.batchNo  G:qtyMT  H:可生产箱数                   │
│     I:生产日期  K:截止日期                                          │
│     → MERGE Material + CREATE Batch + CREATE InventorySnapshot   │
│                                                                  │
│  ⑥ 计划发货解析（月份表，v1.1 新增）                                │
│     T列(index=19)=计划发货量(箱) / C列=SU系数 → plannedMSU         │
│     排除最后合计行                                                  │
│     → CREATE ShipmentPlan + OPTIONAL CREATE SHIPS_PRODUCT 关系   │
│                                                                  │
│  ⑦ 每日排产计划解析（每日数据汇总表，v1.1 新增）                     │
│     三张表：宝洁线/二线/裹膜，从第6行读起                            │
│     列0=planTime, 1=productCode, 11=planMSU, 12=actualMSU        │
│     识别 "change over" / "计划停机" → isChangeOver=true           │
│     → CREATE DailyPlan + OPTIONAL CREATE PLANS_PRODUCT 关系      │
│                                                                  │
│  ⑧ 自动生成 ExceptionCase（v1.1 修复笛卡尔积）                     │
│     先 MATCH Rule LIMIT 1，再分别匹配批次，通过 WITH 传递 r         │
│     规则：AGE-001(≥90天 Critical) / AGE-002(61-89天 High)         │
│            MSU-001(SKU总MSU≥115 High) / FROZEN-001(冻结 Medium)  │
└──────────────────────────┬───────────────────────────────────────┘
                           │ Bolt (neo4j driver)
                           ▼
┌──────────────────────────────────────────────────────────────────┐
│  LAYER 3 — 图数据库 (Neo4j Enterprise 2026.01.4)                 │
│  bolt://localhost:7687                                           │
│                                                                  │
│  主数据节点（永久保留）：                                           │
│  Product · Material · Rule · DDSMeeting · Decision · ActionItem  │
│  Plant · Warehouse · ProductionLine · SourceFile · RiskSignal   │
│                                                                  │
│  运营数据节点（每次导入前 wipe 清空）：                              │
│  Batch · InventorySnapshot · ExceptionCase{source:auto}         │
│  DailyPlan · WeeklyPlan · ShipmentPlan                          │
│                                                                  │
│  关系类型（全集）：                                                 │
│  BELONGS_TO_PRODUCT · BELONGS_TO_MATERIAL · FOR_BATCH           │
│  TRIGGERED_BY · ABOUT · RESOLVES                                 │
│  CAPTURES_DECISION · HAS_RISK_SIGNAL                            │
│  PLANS_PRODUCT（v1.1新增）· SHIPS_PRODUCT（v1.1新增）             │
│                                                                  │
│  节点规模（2026-05-14快照）：                                       │
│  Product:23 · Material:53 · Batch:63 · InventorySnapshot:63     │
│  DailyPlan:1138 · ShipmentPlan:22 · ExceptionCase:10(auto)+10   │
│  Rule:10 · RiskSignal:10 · ProductionRecord:10                  │
└──────────────────────────┬───────────────────────────────────────┘
                           │ AsyncGraphDatabase (neo4j-python-driver)
                           ▼
┌──────────────────────────────────────────────────────────────────┐
│  LAYER 4 — FastAPI 后端 (api/app.py, port 8000)                  │
│                                                                  │
│  /api/query        POST  自然语言→Cypher→结果                     │
│  /api/dashboard    GET   10 Cypher聚合，前端仪表盘数据源           │
│  /api/graph        GET   Schema/Data两种图可视化                   │
│  /api/semantic     GET   语义层预览（schema+glossary+prompt）      │
│  /api/import/run   POST  手动触发Excel导入                         │
│  /api/import/status GET  查看上次导入状态 + 快照时效提示            │
│  /api/overflow     GET   130 MSU爆仓预警计算（v1.1新增）           │
│  /api/health       GET   健康检查                                 │
│  /               GET   静态前端                                   │
│                                                                  │
│  后台线程：APScheduler (scheduler.py) 每日13:00自动导入            │
└──────────────────────────┬───────────────────────────────────────┘
                           │ HTTP / JSON (同源，无CORS问题)
                           ▼
┌──────────────────────────────────────────────────────────────────┐
│  LAYER 5 — 浏览器前端 (ESS UX v0.1/ESS UX v0.0/)                │
│                                                                  │
│  index.html  8个page-section，data-live声明式绑定                 │
│  script.js   loadDashboard(60s) / askAgent() / loadGraphNetwork()│
│  styles.css  深色主题 / 响应式(1600px/980px)                      │
│                                                                  │
│  页面：Overview / Monthly / Weekly / Daily /                      │
│        DDS / Cycle Count / Knowledge Graph / Copilot             │
└──────────────────────────┬───────────────────────────────────────┘
                           │ 可选 —— 仅设置OPENAI_API_KEY后启用
                           ▼
┌──────────────────────────────────────────────────────────────────┐
│  LAYER 6 — 语义层 + LLM (api/semantic_layer.py)                  │
│                                                                  │
│  live_schema()   实时读取Neo4j节点/属性/关系                       │
│  GLOSSARY        12条业务词汇（中英同义词→Cypher片段）               │
│  build_prompt()  组装system prompt → gpt-4o-mini                 │
│  validate()      EXPLAIN校验 → self-correcting重试                │
└──────────────────────────────────────────────────────────────────┘
```

### 2.2 Power Automate 配置说明

**触发条件**（在 Power Automate 中配置）
- 触发器：`When a new email arrives (V3)` — Outlook
- 筛选条件：发件人包含 `@[供应商域名]` 或主题包含 `宝洁产品出入库存表`

**动作**
1. `Apply to each` — 遍历邮件附件
2. 条件：附件名包含 `.xlsx` 且不包含 `~$`
3. `Create file` — 保存到 `C:\PCCESS\ESSmail\[附件名]`

**注意事项**
- Power Automate 需在本机（或同网段服务器）安装 **On-premises Data Gateway**，才能写入本地路径
- 或改用 SharePoint / OneDrive 中转，再由 Python 脚本定时拉取
- 重名文件 Power Automate 默认追加 `(2)`，importer 已处理此情况

### 2.3 Excel 字段映射全表

#### 成品（FG）— 解析自 `成品` 工作表

| Excel列 | 字段名 | 隐藏 | Neo4j节点.属性 |
|---|---|---|---|
| A | 描述 | 否 | `Product.name` |
| B | 基本单位 | 否 | `Product.uom` |
| C | 宝洁物料编码 | 否 | `Product.productCode` ← 主键 |
| D | 标准 SU factor | **是** | `Product.msuFactor` |
| E | 物料编码 | **是** | `Product.materialCode` |
| F | 批次 | 否 | `Batch.batchNo` ← 主键 |
| G | 期末库存(BOX) | 否 | `InventorySnapshot.qty` |
| H | E303库存 | 否 | `InventorySnapshot.e303Qty` |
| I | 待GR可用库存 | 否 | `InventorySnapshot.pendingQty` |
| J | 期末库存标准(MSU) | 否 | `InventorySnapshot.msu` |
| K | 备注（已放行/冻结） | 否 | `Batch.releaseStatus` |
| M | 生产日期 | 否 | `Batch.productionDate` |
| N | 存储时间（天） | 否 | `Batch.storageDays` |
| O | 发货截止日期 | 否 | `Batch.expiryDate` |

#### 皂粒（RM）— 解析自 `皂粒` 工作表

| Excel列 | 字段名 | 说明 | Neo4j节点.属性 |
|---|---|---|---|
| A | 库存状态 | 在途/车间/仓库，合并单元格向下继承 | `InventorySnapshot.stockStatus` |
| B | 描述 | 原料名称 | `Material.name` |
| C | 基本单位 | MT | `Material.uom` |
| D | 宝洁编码 | — | `Material.pgCode` |
| E | 物料编码 | — | `Material.materialCode` ← 主键 |
| F | 批次 | — | `Batch.batchNo` ← 主键 |
| G | 期末库存(MT) | — | `InventorySnapshot.qty` + `Batch.qtyMT` |
| H | 可生产成品(BOX) | 推算值 | `Batch.producibleBoxes` |
| I | 生产日期 | — | `Batch.productionDate` |
| J | 存储时间（天） | — | `Batch.storageDays` |
| K | 使用截止日期 | — | `Batch.expiryDate` |

#### 计划发货（ShipmentPlan）— 解析自月份表（v1.1 新增）

| Excel列 | Index | 字段名 | Neo4j节点.属性 |
|---|---|---|---|
| B | 1 | 宝洁编码 | `ShipmentPlan.productCode` |
| C | 2 | SU factor | `ShipmentPlan.suFactor` |
| T | 19 | 计划发货量(箱) | `ShipmentPlan.plannedQtyCS` |
| — | — | 计算值 T/C | `ShipmentPlan.plannedMSU` |

> 最后一行（合计行）自动排除。

#### 排产计划（DailyPlan）— 解析自每日数据汇总表（v1.1 新增）

| Excel列 | Index | 字段名 | Neo4j节点.属性 |
|---|---|---|---|
| A | 0 | 排产日期 | `DailyPlan.planTime` / `.planDate` |
| B | 1 | 产品编码 | `DailyPlan.productCode` |
| C | 2 | 产品名称 | `DailyPlan.productName` |
| D | 3 | 计划产量(箱) | `DailyPlan.planQtyCS` |
| E | 4 | 实际产量(箱) | `DailyPlan.actualQtyCS` |
| K | 10 | 产品类型 | `DailyPlan.productType`（"成品"/"半品"） |
| L | 11 | 计划MSU | `DailyPlan.planMSU` |
| M | 12 | 实际MSU | `DailyPlan.actualMSU` |
| — | — | 停机识别 | `DailyPlan.isChangeOver`（true/false） |
| — | — | 产线标识 | `DailyPlan.line`（"宝洁线"/"二线"/"裹膜"） |

> 停机行识别条件：产品名含 "change over" / "changeover" / "计划停机"。

### 2.4 与传统 SQL+RPA 的差异

| 维度 | SQL+RPA | 本产品（OWL+Neo4j+语义层） |
|---|---|---|
| 数据建模 | 范式化表 + FK | 本体类 + 关系 + 语义约束 |
| 业务变更 | 改表 + 改脚本 + 改 UI | 改 OWL（Protégé）+ 重新导入 |
| 关系查询 | 多表 JOIN，复杂度随深度爆炸 | Cypher 原生路径 `(a)-[*]->(b)` |
| 新查询 | RPA 录屏 / 人工加报表 | 语义层 + LLM 自动生成 Cypher |
| 数据接入 | 手工上传 / 脚本定时拉取 | Power Automate 自动接收 → 自动导入 |
| 可视化 | 固定报表 / BI 工具 | 实时图可视化 + Schema/Data 切换 |
| 决策推理 | 外挂规则引擎 | 规则即本体公理（可扩展到 SHACL） |

---

## 3. 各模块文件及连接方式 · 可配置部分

### 3.1 目录总览

```
PCCESS/
├── start_ess_agent.bat              一键启动脚本
├── .venv/                           Python 虚拟环境
├── api/                             ─── 后端 Python ────────────────
│   ├── __init__.py                  包标记
│   ├── app.py                       FastAPI 路由 + 静态挂载 + Lifespan
│   ├── dashboard.py                 /api/dashboard 聚合 10 Cypher
│   ├── nl_router.py                 13 意图规则 + LLM 调度
│   ├── semantic_layer.py            Schema 读取 + Glossary + Prompt
│   ├── excel_importer.py            Excel 解析 + wipe + Neo4j CREATE
│   ├── scheduler.py                 APScheduler 每日13:00定时任务
│   └── import_state.json            各供应商最近导入记录（自动生成）
├── ESS UX v0.1/ESS UX v0.0/         ─── 前端静态资源 ────────────
│   ├── index.html                   9 个 .page-section + 导航
│   ├── script.js                    导航 / 预警 / 问答 / 图网络
│   └── styles.css                   深色赛博主题 + 响应式
├── ess_mvp_owl_db/                  ─── 本体与数据 ────────────
│   ├── ess_mvp_ontology.owl         OWL 本体（用 Protégé 编辑）
│   └── neo4j/
│       ├── schema.cypher            约束/索引（唯一键）
│       ├── sample_data.cypher       种子样例
│       └── real_data.cypher         实际业务数据（3116 行）
├── Input/                           原始 Excel / Word 文件
├── PRD&URD/                         需求与设计文档
├── PCC_ESS_Agent_产品说明书.md       本文档（源文件）
├── PCC_ESS_Agent_产品说明书.docx     Word 版
├── PCC_ESS_Agent_使用手册.md         使用手册源文件
├── PCC_ESS_Agent_使用手册.docx       使用手册 Word 版
├── PCC_ESS_Neo4j_查询手册.md         Neo4j 查询手册（v1.1新增）
├── PCC_ESS_Neo4j_查询手册.docx       Neo4j 查询手册 Word 版
└── md_to_docx.py                    Markdown→Word 转换脚本
```

### 3.2 模块职责与连接

#### ① api/app.py — 路由总控 + 生命周期

| 路由 | 方法 | 调用 | 返回 |
|---|---|---|---|
| `/api/query` | POST | `nl_router.handle_query()` | `{answer, cypher, intent, data}` |
| `/api/dashboard` | GET | `dashboard.get_dashboard()` | 完整仪表盘 JSON |
| `/api/graph` | GET | `nl_router.run_cypher()` | `{mode, nodes, edges}` |
| `/api/semantic` | GET | `semantic_layer.live_schema/build_prompt` | 语义层预览 |
| `/api/import/run` | POST | `excel_importer.scan_and_import()` | 导入报告 |
| `/api/import/status` | GET | `import_state.json` + scheduler | 上次运行状态 + 快照时效提示 |
| `/api/overflow` | GET | `excel_importer.compute_overflow_forecast()` | 爆仓预警结果（**v1.1新增**） |
| `/api/health` | GET | — | `{status:"ok"}` |
| `/` | GET | `StaticFiles` → 前端目录 | index.html 等 |

Lifespan：服务启动时自动 `start_scheduler()`，停止时 `stop_scheduler()`。

#### ② api/excel_importer.py — ETL 核心（v1.1 全面重构）

**Dataclass 数据模型：**

| 类名 | 用途 | 对应 Neo4j 节点 |
|---|---|---|
| `XlsxFile` | 文件元信息（路径/供应商/日期） | — |
| `FGRow` | 成品行 | Batch + InventorySnapshot |
| `RMRow` | 皂粒行 | Batch + InventorySnapshot |
| `ShipmentPlanRow` | 计划发货行（v1.1新增） | ShipmentPlan |
| `DailyPlanRow` | 排产计划行（v1.1新增） | DailyPlan |

**函数列表：**

| 函数 | 行号 | 说明 |
|---|---|---|
| `load_state()` | L32 | 读取 import_state.json |
| `save_state()` | L40 | 写入 import_state.json |
| `discover_files()` | L57 | 扫描 ESSmail，每供应商取最新日期文件 |
| `discover_summary_file()` | L92 | 查找每日数据汇总表（v1.1新增） |
| `_find_monthly_sheet()` | L101 | 在工作簿中定位月份表（5月/6月…） |
| `parse_shipment_plan()` | L117 | 解析月份表 T/C/B 列（v1.1新增） |
| `parse_production_plan()` | L151 | 解析宝洁线/二线/裹膜排产（v1.1新增） |
| `parse_fg()` | L265 | 解析成品 sheet |
| `parse_rm()` | L298 | 解析皂粒 sheet |
| `wipe_operational_data()` | L415 | 清空6类运营节点（v1.1新增） |
| `upsert_fg()` | L330 | MERGE Product + CREATE Batch/Snapshot |
| `upsert_rm()` | L373 | MERGE Material + CREATE Batch/Snapshot |
| `upsert_shipment_plan()` | L472 | CREATE ShipmentPlan（v1.1新增） |
| `upsert_daily_plan()` | L431 | CREATE DailyPlan（v1.1新增） |
| `generate_exception_cases()` | L504 | 自动生成4类 ExceptionCase（v1.1修复笛卡尔积） |
| `compute_overflow_forecast()` | L619 | 130 MSU 爆仓预警（v1.1新增，全Neo4j读取） |
| `scan_and_import()` | L709 | 总入口，wipe-before-import 架构（v1.1重构） |

**爆仓预警公式（compute_overflow_forecast）：**

$$\text{base} = \sum_{\text{FG批次}} \text{MSU} - \text{plannedShipmentMSU}$$

然后将最后一个有实际产量（actualMSU>0）行之后的未来宝洁线成品排产行逐行累加：

$$\text{projectedMSU} = \text{base} + \sum_{\substack{宝洁线成品行 \\ \text{isChangeOver}=\text{false}}} \text{planMSU}_i$$

首次 projectedMSU > 130 时触发预警，返回预警日期、产品、该行 MSU。

**Excel 只读保护（v1.1新增）：**
```python
# 全部使用 read_only=True + data_only=True，禁止任何写操作
wb  = load_workbook(f.path,       read_only=True, data_only=True)
swb = load_workbook(summary_path, read_only=True, data_only=True)
```
- `parse_rm(ws)` — 解析皂粒工作表，A列库存状态向下继承
- `upsert_fg(rows, date, vendor)` — 批量 MERGE FG 节点和关系
- `upsert_rm(rows, date, vendor)` — 批量 MERGE RM 节点和关系
- `scan_and_import(force)` — 顶层入口，返回 `{imported, skipped, log}`

#### ③ api/scheduler.py — 定时任务

- `start_scheduler()` — 创建 `AsyncIOScheduler`，注册 `CronTrigger(hour=13, minute=0, timezone="Asia/Shanghai")`（v1.1 从 20:00 改为 13:00）
- `_job()` — 调用 `scan_and_import(force=False)`，记录结果
- `last_run_info()` — 供 `/api/import/status` 查询

#### ④ api/nl_router.py — NL→Cypher 核心

- **INTENTS 列表**（共 13 条）：每条 `{name, keywords, label, cypher}`
- `_match_intent(q)` — 关键词匹配，中英文均支持
- `_extract_batch(q)` — 正则 `\b([0-9]{4}[A-Z0-9]{4,})\b` 识别批次号
- `run_cypher(cy, params)` — 异步 Bolt 执行
- `_llm_cypher(q)` — 语义层 prompt + Self-correcting EXPLAIN
- `handle_query(q)` — 总入口

#### ⑤ api/semantic_layer.py — 语义层

- `live_schema()` — 实时 introspect Neo4j（缓存至下次 force 刷新）
- `GLOSSARY` — 12 条业务词汇（中英同义词 → Cypher 片段）
- `build_prompt()` — 拼装 LLM system prompt
- `validate_cypher()` — EXPLAIN 校验

#### ⑥ api/dashboard.py — 仪表盘聚合

10 条 Cypher 并行，返回结构：
```python
{ "snapshot_date", "overview", "daily", "dds",
  "graph", "alerts", "monthly", "weekly" }
```

### 3.3 可配置部分

#### ◆ 数据接入路径

`api/excel_importer.py` 顶部：
```python
WATCH_DIR = Path(r"C:\PCCESS\ESSmail")
# 库存表 + 每日数据汇总表都放在同一目录
```

#### ◆ 导入时间

`api/scheduler.py`：
```python
CronTrigger(hour=13, minute=0)   # 每日13:00，如需修改改为所需时间（v1.1从20:00改为13:00）
```

#### ◆ Neo4j 连接（环境变量）

| 变量 | 默认 |
|---|---|
| `NEO4J_URI` | `bolt://localhost:7687` |
| `NEO4J_USER` | `neo4j` |
| `NEO4J_PASSWORD` | `<YOUR_PASSWORD>` |

#### ◆ LLM 开关

`OPENAI_API_KEY` 未设置 → 仅 13 预设意图；设置后启用自由语言查询。

#### ◆ 数据快照日期

`api/nl_router.py`：`SNAPSHOT_DATE = "2026-05-07"` — 每次导入新文件后手动更新（或改为自动从图中读取最新 `snapshotDate`）。

#### ◆ 其他配置

参见 v1.0 中：业务词汇表 / 预设意图扩展 / 前端配色 / 刷新频率 / 端口

---

## 4. 排产推演模块

### 4.1 已实现功能（v1.1）

#### DailyPlan 节点（排产计划）

每日从 `YYYY年M月宝洁每日数据汇总表.xlsx` 的三张表解析并导入：

| 产线 | Sheet名 | `DailyPlan.line` |
|---|---|---|
| 宝洁线 | 宝洁线生产计划 | `"宝洁线"` |
| 二线 | 二线生产计划 | `"二线"` |
| 裹膜 | 裹膜生产计划 | `"裹膜"` |

DailyPlan 节点属性：`planId` · `planTime` · `planDate` · `productCode` · `productName` · `planQtyCS` · `actualQtyCS` · `planMSU` · `actualMSU` · `productType` · `isChangeOver` · `line`

关系：`(DailyPlan)-[:PLANS_PRODUCT]->(Product)`

#### ShipmentPlan 节点（计划发货）

从库存表月份表解析，节点属性：`planId` · `productCode` · `suFactor` · `plannedQtyCS` · `plannedMSU` · `vendor`

关系：`(ShipmentPlan)-[:SHIPS_PRODUCT]->(Product)`

#### /api/overflow 爆仓预警接口

**请求：** `GET http://localhost/api/overflow`

**返回示例：**
```json
{
  "overflow": false,
  "currentMSU": 60.26,
  "plannedShipmentMSU": 9.08,
  "baseMSU": 51.18,
  "projectedMSU": 86.41,
  "message": null
}
```

当 overflow=true 时，返回额外字段：
```json
{
  "overflow": true,
  "overflowAt": "2026-05-21",
  "productName": "舒肤佳纯白100gx72",
  "productCode": "80867789",
  "planMSU": 5.2,
  "message": "预计 2026-05-21 排产后总库存将达到 133.5 MSU，超过130 MSU警戒线"
}
```

**计算逻辑：**
1. 从 `InventorySnapshot`（仅 `sourceType='FG'`）加总当前 MSU
2. 从 `ShipmentPlan` 加总计划发货 MSU，得 `baseMSU`
3. 从 `DailyPlan`（宝洁线，按时间排序）找最后 `actualMSU>0` 的行，用实绩替换计划
4. 对该行之后的未来行，跳过 `isChangeOver=true` 和非成品行，逐行累加 `planMSU`
5. 首次超过 130 MSU 即触发预警

---

### 4.2 规划中功能

> 以下为下一阶段设计，尚未实现。

**BOM 倒推推演**

新增节点 `WeeklyPlan` · `BOMLine` · `MaterialRequirement`，支持：
- 按周配置排产 MSU → 倒推 RM 需求量
- 对比 RM 库存，识别哪一周哪种原料会有缺口

$$\text{需求量}_{原料,周} = \sum_{SKU} \text{planMSU}_{SKU,周} \times \frac{1}{\text{msuFactor}_{SKU}} \times \text{bomQty}_{SKU \to 原料}$$

**新增 API 接口（待实现）**

| 路由 | 方法 | 说明 |
|---|---|---|
| `/api/plan/weekly` | GET/POST | 获取/保存周排产计划 |
| `/api/plan/simulate` | POST | 运行 BOM 倒推推演 |
| `/api/plan/bom` | GET | 查看 BOM 配置 |
| `/api/plan/gaps` | GET | 当前物料缺口汇总 |

### 4.6 实现路径

**Phase 1（近期）**：BOM 配置录入 → BOM 数据写入 Neo4j → 手工维护

**Phase 2（中期）**：周排产配置界面 → 推演计算 → 预警生成 → DDS 决策关联

**Phase 3（长期）**：对接 SAP/ERP BOM 自动同步 → 多层级 BOM 展开 → 约束优化推荐排程

---

## 附录 · 快速排错

| 症状 | 原因 | 解决 |
|---|---|---|
| `Connection refused 7687` | Neo4j 未启动 | Neo4j Desktop → Start |
| `/api/import/run` 报错连接拒绝 | Neo4j 未启动 | 同上 |
| 导入显示 `skipped` | 当天文件已处理 | 用 `?force=true` 强制重跑 |
| `/api/semantic` 500 | Neo4j 空库 | 重新导入 `real_data.cypher` |
| 查询返回 0 行 | 快照日期未更新 | 修改 `SNAPSHOT_DATE` 为最新文件日期 |
| 中文查询不命中 | PowerShell 编码 | 直接在浏览器 Copilot 页输入 |
| 预警反复弹出 | 未点 × | 点 × 后本会话不再弹出 |
| LLM 生成 Cypher 报错 | Schema 变更 | `/api/semantic` 会 force 刷新 Schema |
| Power Automate 文件未到 | 未安装 On-premises Gateway | 安装 Gateway 或改用 SharePoint 中转 |

---

*PCC ESS Agent v1.1 · 2026-05-09*

