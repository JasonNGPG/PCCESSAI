# PCC ESS Agent 使用手册

**版本：** 1.1 · **日期：** 2026-05-15  
**适用对象：** ESS 计划员、主管、IT 管理员

---

## 变更历史

| 版本 | 日期 | 变更内容 |
|---|---|---|
| v1.0 | 2026-05-09 | 首版 |
| **v1.1** | **2026-05-15** | **新增爆仓预警查询、排产计划导入说明、定时任务改为13:00、数据文件目录更新、Excel只读保护说明** |

---

## 目录

1. [产品概述](#1-产品概述)
2. [系统启动与停止](#2-系统启动与停止)
3. [日常使用指南](#3-日常使用指南)
4. [数据维护](#4-数据维护)
5. [常见问题排除](#5-常见问题排除)
6. [系统管理员操作](#6-系统管理员操作)

---

## 1. 产品概述

PCC ESS Agent 是宝洁东莞工厂 ESS（Essential Supply & Scheduling）团队的智能供应链助手，提供以下核心功能：

| 功能 | 说明 |
|---|---|
| **库存概览** | 实时显示成品（FG）批次库龄、MSU、状态 |
| **预警提醒** | 自动识别红色/黄色库龄、冻结批次、未处理异常 |
| **爆仓预警** | 按当前排产计划预测是否超过 130 MSU 警戒线（**v1.1新增**） |
| **DDS 支持** | 记录每日 DDS 会议决策与 Action Item |
| **知识图谱** | 可视化产品、物料、批次、规则之间的本体关系 |
| **Copilot 问答** | 用中文自然语言查询任意供应链数据 |
| **自动导入** | 每日 13:00 自动读取供应商 Excel，无需手工操作（**v1.1从20:00改为13:00**） |

**访问地址：** 打开浏览器，输入 `http://localhost`

---

## 2. 系统启动与停止

### 2.1 启动系统（每次使用前）

**前提条件：** Neo4j 数据库必须先启动。

**第一步：启动 Neo4j**

1. 打开 **Neo4j Desktop**
2. 找到项目 `PCCESS` → 点击数据库旁边的 **Start** 按钮
3. 等待状态变为绿色 `Running`（约 10–20 秒）

**第二步：启动 ESS Agent 后端**

双击桌面的 `start_ess_agent.bat`。脚本会自动完成以下步骤，**无需手动打开浏览器**：

| 步骤 | 说明 |
|---|---|
| ① 激活环境 | 自动加载 Python 虚拟环境 |
| ② 后台启动 | uvicorn 在后台运行，日志写入 `uvicorn.log` |
| ③ 健康检查 | 每秒轮询 `/api/health`，最多等待 15 秒 |
| ④ 成功 → 开浏览器 | 自动打开默认浏览器访问 `http://localhost` |
| ④ 失败 → 弹窗报错 | 弹出 Windows 对话框，显示错误原因（如 Neo4j 未启动、端口占用） |

**启动失败时**：查看弹窗中的错误信息，或打开 `C:\PCCESS\uvicorn.log` 查看完整日志。

**第三步：确认成功**

浏览器自动弹出并显示 ESS Agent 仪表盘界面，无需额外操作。

> 如果 Neo4j 未启动，15 秒后会弹出错误提示"Neo4j connection failed"，先启动 Neo4j 再重新运行 bat 即可。

### 2.2 停止系统

- **停止后端：** 在命令窗口按 `Ctrl + C`
- **停止 Neo4j：** Neo4j Desktop → Stop 按钮

> 日常使用中可以让后端持续运行，只需在不使用时关闭浏览器页面即可。

### 2.3 开机自启（可选，IT 设置）

如需开机自动启动，联系 IT 将 `start_ess_agent.bat` 加入 Windows 任务计划程序，触发条件设为"用户登录时"。

---

## 3. 日常使用指南

### 3.1 页面导航

左侧导航栏包含 8 个功能页面，点击即可切换：

| 页面名称 | 用途 |
|---|---|
| **Overview** | 整体概况：批次总数、当日各状态分布、图谱规模 |
| **Monthly** | 月度视图：MSU 趋势、月产量对比 |
| **Weekly** | 周度视图：周排产完成率、SKU 维度库存 |
| **Daily** | 每日重点：库龄异常、生产计划 vs 实绩、DDS 预警 |
| **DDS** | 会议管理：最近决策记录、Action Item 跟进 |
| **Cycle Count** | 盘点管理：盘点计划、差异与调查状态 |
| **Knowledge Graph** | 本体图谱可视化，查看节点关系 |
| **Copilot** | 自然语言问答助手 |

### 3.2 预警提醒

- 系统启动后，**Overview 和 Daily 页面顶部**会自动弹出最新预警浮窗
- 预警类型：
  - 🔴 **红色库龄**：批次库龄 ≥ 90 天，需立即处理
  - 🟡 **黄色库龄**：批次库龄 61–89 天，需关注
  - 🔵 **冻结批次**：状态为 Frozen，需确认是否可释放
  - ⚠️ **未处理异常**：ExceptionCase 状态为 Open，需跟进
- 点击右上角 **×** 关闭该预警浮窗（关闭后当次打开浏览器期间不再弹出）
- **Daily 页面**的预警列表不受关闭影响，始终显示完整列表
- 数据每 **60 秒**自动刷新，无需手动刷新页面

### 3.3 使用 Copilot 问答

1. 点击左侧导航 **Copilot**
2. 在底部输入框输入问题（支持中文）
3. 按 **Enter** 或点击发送按钮

**示例问题：**

```
库龄超过90天的批次有哪些？
目前冻结的成品批次
MSU 汇总是多少？
未处理的异常有哪些？
原料批次还剩多少？
批次号 6025A66471 的详情
最近的生产记录
本周生产计划
```

**快捷入口：** 各页面的数据卡片上的蓝色标签（如"查看红色预警"）可一键跳转到 Copilot 并自动填入对应问题。

> 如果配置了 `OPENAI_API_KEY`，还可以提问任意自由语言问题，如"哪些 SKU 的 RM 库存低于安全库存？"

### 3.4 知识图谱

1. 点击左侧导航 **Knowledge Graph**
2. 默认显示 **本体 Schema 视图**（节点类型气泡，大小代表数量）
3. 点击右上角 **Data 视图** 可切换为真实数据关系图
4. **点击任意节点**：右侧弹出浮窗，显示该节点的全部属性
5. 使用 **按标签筛选** 下拉菜单可只显示某类节点（如 Batch、Product）
6. 鼠标滚轮缩放，拖拽移动画布

---

## 4. 数据维护

### 4.1 每日数据自动导入

系统配置了 **每日 13:00 自动导入**，无需任何手工操作：

1. 供应商发送 Excel 附件到 Outlook（库存表 + 每日数据汇总表）
2. Power Automate 自动将附件保存到 `ESSmail\` 目录
3. ESS Agent 每日 13:00 自动读取新文件并导入 Neo4j
4. 导入流程：预读所有文件 → 全部成功才清空旧数据 → 写入新数据（任何文件异常则保留旧数据不变）
5. 同时导入：成品批次（FG）+ 皂粒批次（RM）+ 计划发货（ShipmentPlan）+ 排产计划（DailyPlan）

> **数据安全**：系统以只读方式打开所有 Excel 文件，不会修改任何 Excel 文件内容。

**确认是否导入成功：**

- 打开 Copilot，输入"库存总览"，查看批次数量是否有变化
- 或在浏览器访问：`http://localhost/api/import/status`

### 4.2 手动触发导入（临时）

如果需要立即导入，不等待定时任务：

**方法一：浏览器**

访问 `http://localhost/api/import/run`（POST 请求），或在 PowerShell 中：

```
Invoke-WebRequest -Uri http://localhost/api/import/run -Method POST
```

**方法二：强制重新导入已处理文件**

```
Invoke-WebRequest -Uri "http://localhost/api/import/run?force=true" -Method POST
```

### 4.3 查看导入状态

```
http://localhost/api/import/status
```

返回信息包含：上次导入时间、导入文件名、成功行数（FG/RM/排产计划行数/计划发货行数）、快照日期是否为今日。

### 4.4 查看爆仓预警（v1.1 新增）

```
http://localhost/api/overflow
```

返回当前按排产计划预测的库存峰值是否会超过 130 MSU 警戒线：

| 字段 | 说明 |
|---|---|
| `overflow` | true/false — 是否触发爆仓预警 |
| `currentMSU` | 当前 FG 成品库存总 MSU |
| `plannedShipmentMSU` | 本月计划发货 MSU |
| `baseMSU` | 净库存（currentMSU − plannedShipmentMSU） |
| `projectedMSU` | 加入未来排产后的预测峰值 MSU |
| `overflowAt` | （overflow=true时）预计超仓日期 |
| `message` | 预警详情描述 |

### 4.5 更新快照日期

每次导入新日期的 Excel 文件后，快照日期自动从文件名提取（文件日期 +1 天），**无需手动修改代码**。

如需对接新供应商 Excel 文件：

1. 确认新供应商文件命名格式包含日期（如 `供应商名 宝洁产品出入库存表2026.5.9.xlsx`）
2. 将文件放入 `ESSmail\` 目录
3. 修改 `api/excel_importer.py` 中 `VENDORS` 列表，添加供应商名称关键词
4. 手动触发一次导入验证

### 4.6 本体维护（高级）

如需修改业务规则或节点类型：

1. 打开 **Protégé** 软件
2. 加载 `ess_mvp_owl_db/ess_mvp_ontology.owl`
3. 修改类/属性/关系定义
4. 保存 OWL 文件
5. 如需同步到 Neo4j，联系 IT 执行对应的 Cypher 迁移脚本

---

## 5. 常见问题排除

### 5.1 打开 localhost 空白或无法连接

| 检查项 | 解决方法 |
|---|---|
| 后端是否启动？ | 双击运行 `start_ess_agent.bat` |
| 命令窗口是否报错？ | 查看命令窗口红色错误信息 |
| Neo4j 是否启动？ | Neo4j Desktop → 确认状态为 Running |
| 端口是否被占用？ | `netstat -ano | findstr 8000`，结束占用进程 |

### 5.2 页面数据不更新 / 全部显示 0

| 原因 | 解决方法 |
|---|---|
| Neo4j 未启动 | Neo4j Desktop → Start |
| 快照日期与数据不匹配 | 重新导入最新库存表（快照日期自动提取，无需手动改代码） |
| 数据库为空 | 在 Neo4j Browser 运行 `real_data.cypher` |

### 5.3 Copilot 无响应 / 报错

| 症状 | 原因 | 解决方法 |
|---|---|---|
| 返回"暂无数据" | 关键词未命中且无 LLM | 换用预设问题，或配置 OpenAI Key |
| 返回 500 错误 | Neo4j 连接断开 | 重启 Neo4j，刷新页面 |
| 查询结果为空 | 快照日期偏移 | 重新导入最新库存表 |

### 5.4 自动导入未触发

| 检查项 | 解决方法 |
|---|---|
| 文件是否在正确目录？ | 确认文件在 `ESSmail\` 目录 |
| 文件名是否含日期？ | 格式需含 `YYYY.M.D` 或 `YYYY-M-D` |
| 是否已处理过当天文件？ | 使用 `?force=true` 强制重跑 |
| Power Automate 是否正常？ | 检查 Power Automate 流运行记录 |
| On-premises Gateway 是否运行？ | 检查任务栏 Gateway 图标状态 |

### 5.5 知识图谱无法显示

| 原因 | 解决方法 |
|---|---|
| 浏览器无网络（CDN） | 首次加载需联网获取 vis-network 库 |
| Neo4j 无数据 | 导入 `sample_data.cypher` 或 `real_data.cypher` |
| 节点过多卡顿 | 切换为 Schema 视图，或缩小 LIMIT 参数 |

---

## 6. 系统管理员操作

### 6.1 环境与依赖

| 组件 | 版本 | 安装位置 |
|---|---|---|
| Python | 3.14 | `C:\PCCESS\.venv\` |
| Neo4j | Enterprise 2026.01.4 | Neo4j Desktop |
| FastAPI + uvicorn | 最新 | `.venv\Lib\site-packages\` |
| APScheduler | 最新 | `.venv\Lib\site-packages\` |
| openpyxl | 最新 | `.venv\Lib\site-packages\` |

**重新安装依赖：**

```
cd C:\PCCESS
.\.venv\Scripts\activate.ps1
pip install fastapi "uvicorn[standard]" neo4j apscheduler openpyxl python-docx
```

### 6.2 Neo4j 连接配置

连接参数在各 API 模块顶部，可通过环境变量覆盖：

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `NEO4J_URI` | `bolt://localhost:7687` | 数据库地址 |
| `NEO4J_USER` | `neo4j` | 用户名 |
| `NEO4J_PASSWORD` | `<YOUR_PASSWORD>` | 密码 |

修改方式（PowerShell，临时）：

```
$env:NEO4J_URI = "bolt://新地址:7687"
$env:NEO4J_PASSWORD = "新密码"
```

或在 `start_ess_agent.bat` 中加入 `set` 命令永久生效。

### 6.3 启用 LLM 自由查询

```
$env:OPENAI_API_KEY = "sk-你的密钥"
```

设置后重启后端，Copilot 将支持任意自然语言查询。模型使用 `gpt-4o-mini`（低成本）。

### 6.4 重置数据库

**谨慎操作：以下会清除所有数据。**

在 Neo4j Browser（`http://localhost:7474`）中执行：

```
MATCH (n) DETACH DELETE n;
```

然后重新导入：

```
# 在 Neo4j Browser 中运行以下文件内容：
# 1. ess_mvp_owl_db/neo4j/schema.cypher   （建索引）
# 2. ess_mvp_owl_db/neo4j/real_data.cypher（导入数据）
```

### 6.5 日志查看

- **后端日志：** 启动命令窗口中实时显示
- **导入日志：** `http://localhost/api/import/status` → `log` 字段
- **Neo4j 日志：** Neo4j Desktop → `Open Folder` → `logs/`

### 6.6 更新前端界面

前端文件位于 `ESS UX v0.1/ESS UX v0.0/`，修改后**无需重启后端**，刷新浏览器即可生效（F5 或 Ctrl+R）。

如修改了 `api/` 下的 Python 文件，后端会自动热重载（`--reload` 模式已启用）。

### 6.7 文件备份建议

| 文件/目录 | 重要度 | 建议 |
|---|---|---|
| `ess_mvp_owl_db/ess_mvp_ontology.owl` | ⭐⭐⭐ 最高 | 每次修改后备份 |
| `api/import_state.json` | ⭐⭐ 中 | 记录导入历史，误删后需重新导入 |
| `C:\PCCESS\ESSmail\` | ⭐⭐ 中 | 原始 Excel 源文件，建议定期归档 |
| `ess_mvp_owl_db/neo4j/real_data.cypher` | ⭐⭐ 中 | 可重建数据库的种子文件 |
| `ESS UX v0.1/` | ⭐ 低 | 前端代码，有版本历史可恢复 |

---

*PCC ESS Agent 使用手册 v1.0 · 2026-05-09*
