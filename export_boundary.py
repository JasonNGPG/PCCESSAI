"""Export data boundary tables to Excel in UAT&BPL folder."""
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

OUT = os.path.join(os.path.dirname(__file__), 'UAT&BPL', 'PCC_ESS_Agent_数据维护边界说明.xlsx')

C_NAV   = 'FF1F3864'
C_S1    = 'FF1F497D'
C_S2    = 'FF7B2D2D'
C_S3    = 'FF17596B'
C_ROW1  = 'FFFFFFFF'
C_ROW2  = 'FFEFF5FB'
C_WARN  = 'FFFFF0CC'
C_GREEN = 'FFE2EFDA'
C_RED   = 'FFFCE4E4'
WHITE   = 'FFFFFFFF'

def border(color='FFB0C4D8'):
    s = Side(border_style='thin', color=color)
    return Border(left=s, right=s, top=s, bottom=s)

B = border()

wb = openpyxl.Workbook()
ws = wb.active
ws.title = '数据维护边界'

# Column widths
widths = [28, 30, 36, 42]
for i, w in enumerate(widths, 1):
    ws.column_dimensions[get_column_letter(i)].width = w

def hrow(ws, row, text, bg, span=4, h=24):
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=span)
    c = ws.cell(row=row, column=1, value=text)
    c.font = Font(bold=True, color=WHITE, size=11, name='微软雅黑')
    c.fill = PatternFill('solid', fgColor=bg)
    c.alignment = Alignment(horizontal='left', vertical='center')
    c.border = B
    for ci in range(2, span+1):
        ws.cell(row=row, column=ci).border = B
    ws.row_dimensions[row].height = h

def header_row(ws, row, cols, bg=None):
    for ci, txt in enumerate(cols, 1):
        c = ws.cell(row=row, column=ci, value=txt)
        c.font = Font(bold=True, color=WHITE, size=10, name='微软雅黑')
        c.fill = PatternFill('solid', fgColor=bg or C_NAV)
        c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        c.border = B
    ws.row_dimensions[row].height = 28

def data_row(ws, row, vals, row_bg=C_ROW1, col_bgs=None, h=52):
    for ci, val in enumerate(vals, 1):
        c = ws.cell(row=row, column=ci, value=val)
        c.font = Font(name='微软雅黑', size=10)
        c.alignment = Alignment(vertical='center', wrap_text=True)
        c.border = B
        bg = (col_bgs[ci-1] if col_bgs and ci <= len(col_bgs) else None) or row_bg
        c.fill = PatternFill('solid', fgColor=bg)
    ws.row_dimensions[row].height = h

r = 1

# ── Title ──────────────────────────────────────────────────────────────────
hrow(ws, r, '  PCC ESS Agent · 数据维护边界说明  ·  v1.0  ·  2026-05-12', C_NAV, h=30)
r += 1

# ── Section 1: 业务用户可自行操作 ────────────────────────────────────────────
hrow(ws, r, '  一、业务用户可自行操作（无需 IT）', C_S1)
r += 1
header_row(ws, r, ['操作', '方式', '触发路径', '备注'], C_S1)
r += 1

s1_data = [
    ('每日库存数据更新（FG / RM）',
     '供应商发邮件附件 → Power Automate 自动保存到\nC:\\PCCESS\\outlookexcel\\',
     '全自动流程，每日 20:00 APScheduler 触发导入；\n新 SKU 首次出现自动建节点，无需预注册',
     '✅ 零人工干预\n新 SKU 自动建 Product / Batch 节点（前提：Excel D 列 msuFactor 已填写）'),
    ('手动触发当日导入',
     'Postman 或浏览器调用\nPOST http://localhost/api/import/run',
     '不用进代码，API 一键触发；\nforce=true 可强制重新导入',
     '✅ 无需 IT\n等同于提前执行当天 20:00 任务'),
    ('Copilot 自然语言查询',
     '前端 Copilot 页面文本框输入问题，回车发送',
     '13 个预设意图关键词匹配（0延迟）;\n设置 OPENAI_API_KEY 后启用自由语言 LLM 查询',
     '✅ 纯只读\n不写入任何数据'),
    ('预警浮窗关闭',
     '点击 Overview / Daily 顶部浮窗右上角 ×',
     'sessionStorage 记录关闭状态，当次会话内不再弹出；\n60 秒自动刷新也不会重弹',
     '✅ 前端 UI 状态，自动消亡\n刷新页面后恢复'),
]

for i, row_data in enumerate(s1_data):
    bg = C_GREEN if i % 2 == 0 else 'FFD6EDCE'
    data_row(ws, r, row_data, row_bg=bg)
    r += 1

r += 1  # spacer

# ── Section 2: 需要 IT 介入 ───────────────────────────────────────────────────
hrow(ws, r, '  二、需要 IT 介入修改的数据边界', C_S2)
r += 1
header_row(ws, r, ['类别', '数据 / 配置项', '位置', '为何需要 IT'], C_S2)
r += 1

s2_data = [
    ('规则节点',
     'Rule：ruleCode / ruleName / ruleCategory / severityDefault / phaseEnabledFrom',
     'Neo4j 数据库',
     '无前端 CRUD 界面；需直接在 Neo4j Browser 执行 Cypher 写入/修改'),
    ('异常记录',
     'ExceptionCase：状态变更（Open → Closed）、手工新建异常',
     'Neo4j 数据库',
     '同上，没有业务用户操作界面；目前只能读，不能从前端写'),
    ('DDS 决策 / 会议 / 行动',
     'DDSMeeting / Decision / ActionItem / Constraint',
     'Neo4j 数据库',
     '无前端写入表单，只能通过 Copilot 查询读取；写入需 IT 跑 Cypher'),
    ('产品主数据修正',
     'Product.msuFactor / Product.speed / Product.uom\n（超出 Excel 隐藏列范围的修正）',
     'Neo4j 数据库\n或 Excel 隐藏 D 列',
     'msuFactor 通过 Excel 导入自动同步；若需单独修正某 SKU 的值须直接改 Neo4j'),
    ('物料主数据',
     'Material.shelfLifeDays / testValidityDays / materialType',
     'Neo4j 数据库',
     '皂粒 Excel 不含这些字段；需 IT 在初始导入或 schema.cypher 中设置'),
    ('BOM 物料清单（Phase 2）',
     'BOMLine：FG→RM 的用量关系（bomId / parentCode / childCode / qty）',
     'Neo4j（尚未实现）',
     'Phase 2 功能，需 IT 设计数据模型并建节点；业务侧提供 BOM 表即可'),
    ('预设意图关键词',
     'INTENTS 列表（13条）：触发词 + Cypher 模板',
     'api/nl_router.py 源码',
     '硬编码在 Python 文件；新增/修改意图需 IT 改代码后重启服务'),
    ('业务词汇表（GLOSSARY）',
     '12 条中英同义词 → Cypher 映射（如"红色"→ ageDays>=90）',
     'api/semantic_layer.py 源码',
     '同上，硬编码；新业务术语需 IT 在代码中添加条目'),
    ('定时任务时间',
     'CronTrigger(hour=20, minute=0, timezone=Asia/Shanghai)',
     'api/scheduler.py 源码',
     '需 IT 修改 hour 参数后重启服务'),
    ('数据接入路径',
     'WATCH_DIR = C:\\PCCESS\\outlookexcel',
     'api/excel_importer.py 源码',
     '路径变更（如换服务器、改 OneDrive 中转）需 IT 修改常量'),
    ('Neo4j 连接凭证',
     'NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD',
     '.env 文件 / 环境变量',
     '需 IT 配置；密码变更后须同步更新 .env 并重启服务'),
    ('LLM 接入配置',
     'LLM_API_KEY / LLM_BASE_URL / LLM_MODEL',
     '.env 文件 / 环境变量',
     'Key 过期或切换模型（如 gpt-4o）需 IT 更新'),
    ('图谱 Schema 约束/索引',
     'schema.cypher 中的 UNIQUE 约束',
     'Neo4j 数据库 / schema.cypher',
     '新增节点类型或主键变更需 IT 跑脚本'),
]

for i, row_data in enumerate(s2_data):
    bg = C_ROW2 if i % 2 == 0 else C_ROW1
    col_bgs = [None, None, C_WARN, None]
    data_row(ws, r, row_data, row_bg=bg, col_bgs=[bg, bg, C_WARN, bg])
    r += 1

r += 1

# ── Section 3: 关键结论 ───────────────────────────────────────────────────────
hrow(ws, r, '  三、关键结论与 Phase 2 优先建议', C_S3)
r += 1

conclusions = [
    ('产品定位',
     '当前系统本质上是\n只读仪表盘 + 单向写入（Excel → Neo4j）',
     '业务用户的唯一写入渠道是通过供应商邮件附件触发自动导入，\n其余操作全是只读查询'),
    ('最大日常维护痛点',
     'DDS 决策 / 异常状态 / ActionItem\n目前没有前端写入界面',
     '每次 DDS 会议后形成的决策、关闭的异常、新增的 ActionItem\n均须 IT 直接操作 Neo4j，建议 Phase 2 优先补充这三类实体的前端表单'),
    ('新 SKU 上线',
     '✅ 无需 IT，随供应商 Excel 自动写入',
     '唯一前提：供应商在 Excel D 列（隐藏）填写正确的 msuFactor；\n否则新 SKU 的 MSU 折算全部为 0，库存预警失效'),
    ('业务逻辑配置',
     '❌ 全部硬编码在 Python 源码中',
     '规则阈值（如 90 天）、意图关键词、词汇表、定时时间\n均需 IT 改代码后重启服务，建议 Phase 2 改为配置化'),
]

header_row(ws, r, ['结论项', '现状', '说明 / Phase 2 建议'], C_S3)
r += 1
ws.column_dimensions['C'].width = 58
for i, (item, status, note) in enumerate(conclusions):
    bg = C_ROW2 if i % 2 == 0 else C_ROW1
    c1 = ws.cell(row=r, column=1, value=item)
    c2 = ws.cell(row=r, column=2, value=status)
    c3 = ws.cell(row=r, column=3, value=note)
    # merge cols 3-4 for note
    ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=4)
    for c, b in zip([c1, c2, c3], [bg, C_WARN if '❌' in status else C_GREEN, bg]):
        c.font = Font(name='微软雅黑', size=10)
        c.alignment = Alignment(vertical='center', wrap_text=True)
        c.border = B
        c.fill = PatternFill('solid', fgColor=b)
    ws.cell(row=r, column=4).border = B
    ws.row_dimensions[r].height = 55
    r += 1

ws.freeze_panes = 'A2'
wb.save(OUT)
print(f'Saved: {OUT}')
