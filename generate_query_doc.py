"""Generate PCC ESS Neo4j Query Handbook Word document."""
from docx import Document
from docx.shared import Pt, RGBColor, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

doc = Document()

# ── Page margins ──
section = doc.sections[0]
section.top_margin    = Cm(2)
section.bottom_margin = Cm(2)
section.left_margin   = Cm(2.5)
section.right_margin  = Cm(2.5)

# ── Helpers ──
def heading1(text):
    p = doc.add_heading(text, level=1)
    run = p.runs[0]
    run.font.color.rgb = RGBColor(0x1F, 0x49, 0x7D)
    run.font.size = Pt(15)

def heading2(text):
    p = doc.add_heading(text, level=2)
    run = p.runs[0]
    run.font.color.rgb = RGBColor(0x2E, 0x74, 0xB5)
    run.font.size = Pt(12)

def body(text):
    p = doc.add_paragraph(text)
    if p.runs:
        p.runs[0].font.size = Pt(10.5)

def code_block(text):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent   = Cm(0.5)
    p.paragraph_format.space_before  = Pt(3)
    p.paragraph_format.space_after   = Pt(6)
    pPr = p._p.get_or_add_pPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), 'EEF4FB')
    pPr.append(shd)
    run = p.add_run(text)
    run.font.name  = 'Courier New'
    run.font.size  = Pt(9)
    run.font.color.rgb = RGBColor(0x1A, 0x3A, 0x5C)

def note(text):
    p = doc.add_paragraph()
    run = p.add_run('📌 ' + text)
    run.font.size    = Pt(9.5)
    run.font.italic  = True
    run.font.color.rgb = RGBColor(0x60, 0x60, 0x60)
    p.paragraph_format.left_indent = Cm(0.3)
    p.paragraph_format.space_after = Pt(8)

def divider():
    doc.add_paragraph()

# ════════════════════════════════════════════════
# Title
# ════════════════════════════════════════════════
title = doc.add_heading('PCC ESS MVP — Neo4j 语义查询手册', level=0)
title.alignment = WD_ALIGN_PARAGRAPH.CENTER
title.runs[0].font.color.rgb = RGBColor(0x1F, 0x49, 0x7D)
title.runs[0].font.size = Pt(20)

sub = doc.add_paragraph('数据快照日期：2026-04-14　　图数据库：Neo4j Enterprise 2026.01.4')
sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
sub.runs[0].font.size = Pt(10)
sub.runs[0].font.color.rgb = RGBColor(0x70, 0x70, 0x70)
divider()

# ════════════════════════════════════════════════
# 一、节点总览
# ════════════════════════════════════════════════
heading1('一、数据库节点总览')
body('运行以下查询，快速确认所有节点类型及导入数量：')
code_block(
    'MATCH (n)\n'
    'RETURN labels(n)[0] AS type, count(n) AS count\n'
    'ORDER BY count DESC;'
)
note('预期结果：Batch(98)、InventorySnapshot(63)、Material(52)、Product(22) 等共 13 种节点类型。')
divider()

# ════════════════════════════════════════════════
# 二、90天库龄
# ════════════════════════════════════════════════
heading1('二、成品库龄 90 天监控查询')

heading2('2.1  全批次库龄色阶视图')
body('按库龄天数降序显示所有 FG 批次，自动标注绿 / 黄 / 红三级预警色阶。')
code_block(
    "MATCH (b:Batch {sourceType: 'FG'})\n"
    "WHERE b.storageDays IS NOT NULL\n"
    "MATCH (b)-[:BELONGS_TO_PRODUCT]->(p:Product)\n"
    "OPTIONAL MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b)\n"
    "RETURN\n"
    "  p.productCode     AS 宝洁编码,\n"
    "  p.name            AS 产品名称,\n"
    "  b.batchNo         AS 批次号,\n"
    "  b.storageDays     AS 库龄天数,\n"
    "  b.releaseStatus   AS 释放状态,\n"
    "  inv.qty           AS 库存箱数,\n"
    "  round(inv.msu, 4) AS MSU,\n"
    "  CASE\n"
    "    WHEN b.storageDays >= 90 THEN '红色-超期'\n"
    "    WHEN b.storageDays >= 61 THEN '黄色-预警'\n"
    "    ELSE                          '绿色-正常'\n"
    "  END AS 预警色阶\n"
    "ORDER BY b.storageDays DESC;"
)
note('当前：黄色预警 5 批次（最高 79 天），无红色超期批次。')

heading2('2.2  仅看红色批次（≥ 90 天，需立即冻结）')
body('筛选已超过 SOP 90 天上限的批次，触发冻结与宝洁沟通流程。')
code_block(
    "MATCH (b:Batch {sourceType: 'FG'})\n"
    "WHERE b.storageDays >= 90\n"
    "MATCH (b)-[:BELONGS_TO_PRODUCT]->(p:Product)\n"
    "OPTIONAL MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b)\n"
    "RETURN\n"
    "  p.productCode   AS 宝洁编码,\n"
    "  p.name          AS 产品名称,\n"
    "  b.batchNo       AS 批次号,\n"
    "  b.storageDays   AS 库龄天数,\n"
    "  b.releaseStatus AS 释放状态,\n"
    "  inv.qty         AS 库存箱数\n"
    "ORDER BY b.storageDays DESC;"
)
note('SOP 4.1.5：超 90 天须换红卡、T 系统备注不合格、严禁出货，等待宝洁处理意见。')

heading2('2.3  黄色预警批次（61 – 89 天，需加速出货）')
body('显示处于 61–89 天警戒区间的批次，附当前库存量，用于制定优先发货计划。')
code_block(
    "MATCH (b:Batch {sourceType: 'FG'})\n"
    "WHERE b.storageDays >= 61 AND b.storageDays < 90\n"
    "MATCH (b)-[:BELONGS_TO_PRODUCT]->(p:Product)\n"
    "OPTIONAL MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b)\n"
    "RETURN\n"
    "  p.productCode     AS 宝洁编码,\n"
    "  p.name            AS 产品名称,\n"
    "  b.batchNo         AS 批次号,\n"
    "  b.storageDays     AS 库龄天数,\n"
    "  inv.qty           AS 库存箱数,\n"
    "  round(inv.msu, 4) AS MSU\n"
    "ORDER BY b.storageDays DESC;"
)
note('重点关注：6025A66471（芦荟115g，79天）、6025A66472（海盐100g，79天），距红线仅约 11 天。')
divider()

# ════════════════════════════════════════════════
# 三、115 MSU
# ════════════════════════════════════════════════
heading1('三、115 MSU 阈值查询')

heading2('3.1  按 SKU 汇总 MSU，对照 115 阈值')
body('将同一产品下所有批次的 MSU 加总，与 115 MSU 库存上限进行对比。')
code_block(
    "MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)\n"
    "      -[:BELONGS_TO_PRODUCT]->(p:Product)\n"
    "WITH\n"
    "  p.productCode AS 宝洁编码,\n"
    "  p.name        AS 产品名称,\n"
    "  sum(inv.msu)  AS 总MSU,\n"
    "  sum(inv.qty)  AS 总箱数,\n"
    "  count(b)      AS 批次数\n"
    "RETURN\n"
    "  宝洁编码, 产品名称, 批次数, 总箱数,\n"
    "  round(总MSU, 4) AS 总MSU,\n"
    "  CASE\n"
    "    WHEN 总MSU > 115 THEN '超115 MSU上限'\n"
    "    WHEN 总MSU > 100 THEN '接近上限'\n"
    "    ELSE                  '正常'\n"
    "  END AS MSU状态\n"
    "ORDER BY 总MSU DESC;"
)
note('当前所有 SKU 均低于 115 MSU，最高为 80867789（纯白100g×72）约 26.97 MSU。')

heading2('3.2  超过 115 MSU 的 SKU（直接筛选）')
body('只返回超出阈值的 SKU，用于触发 FG_115_MSU 异常规则。')
code_block(
    "MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)\n"
    "      -[:BELONGS_TO_PRODUCT]->(p:Product)\n"
    "WITH p.productCode AS 宝洁编码,\n"
    "     p.name        AS 产品名称,\n"
    "     sum(inv.msu)  AS 总MSU,\n"
    "     sum(inv.qty)  AS 总箱数\n"
    "WHERE 总MSU > 115\n"
    "RETURN 宝洁编码, 产品名称,\n"
    "       round(总MSU, 4) AS 总MSU, 总箱数\n"
    "ORDER BY 总MSU DESC;"
)

heading2('3.3  批次级 MSU 明细下钻（指定 SKU）')
body('将编码替换为目标产品，查看单个 SKU 下各批次的 MSU 贡献与库龄。')
code_block(
    "// 将 '80867789' 替换为需要下钻的宝洁编码\n"
    "MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)\n"
    "      -[:BELONGS_TO_PRODUCT]->(p:Product {productCode: '80867789'})\n"
    "RETURN\n"
    "  p.name            AS 产品名称,\n"
    "  b.batchNo         AS 批次号,\n"
    "  b.storageDays     AS 库龄天数,\n"
    "  b.releaseStatus   AS 状态,\n"
    "  inv.qty           AS 箱数,\n"
    "  round(inv.msu, 4) AS MSU\n"
    "ORDER BY b.storageDays DESC;"
)
divider()

# ════════════════════════════════════════════════
# 四、ExceptionCase
# ════════════════════════════════════════════════
heading1('四、异常案例（ExceptionCase）查询')

heading2('4.1  所有开放异常一览')
body('关联 ExceptionCase → Rule → Batch → Product → InventorySnapshot，完整呈现风险链。')
code_block(
    "MATCH (exc:ExceptionCase)-[:ABOUT]->(b:Batch)\n"
    "MATCH (exc)-[:TRIGGERED_BY]->(r:Rule)\n"
    "OPTIONAL MATCH (b)-[:BELONGS_TO_PRODUCT]->(p:Product)\n"
    "OPTIONAL MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b)\n"
    "RETURN\n"
    "  exc.severity      AS 严重度,\n"
    "  r.ruleName        AS 触发规则,\n"
    "  b.batchNo         AS 批次号,\n"
    "  p.name            AS 产品名称,\n"
    "  b.storageDays     AS 库龄天数,\n"
    "  b.releaseStatus   AS 批次状态,\n"
    "  inv.qty           AS 库存箱数,\n"
    "  exc.triggerReason AS 触发原因\n"
    "ORDER BY exc.severity, b.storageDays DESC;"
)
note('当前共 10 条：6 条 High（冻结批次）+ 4 条 Medium（黄色预警批次）。')

heading2('4.2  综合风险仪表盘（库龄 + MSU 双维度）')
body('按 SKU 同时呈现 MSU 水位和最大库龄，用于 DDS 会议快速决策。')
code_block(
    "MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)\n"
    "      -[:BELONGS_TO_PRODUCT]->(p:Product)\n"
    "WITH\n"
    "  p.productCode AS code, p.name AS name,\n"
    "  sum(inv.msu)  AS totalMSU,\n"
    "  max(b.storageDays) AS maxDays,\n"
    "  count(CASE WHEN b.storageDays >= 90 THEN 1 END) AS redBatches,\n"
    "  count(CASE WHEN b.storageDays >= 61\n"
    "              AND b.storageDays < 90 THEN 1 END)  AS yellowBatches\n"
    "RETURN\n"
    "  code, name,\n"
    "  round(totalMSU, 2) AS 总MSU,\n"
    "  maxDays            AS 最大库龄天数,\n"
    "  redBatches         AS 红色批次数,\n"
    "  yellowBatches      AS 黄色批次数\n"
    "ORDER BY totalMSU DESC, maxDays DESC;"
)
divider()

# ════════════════════════════════════════════════
# 五、关系图可视化
# ════════════════════════════════════════════════
heading1('五、关系图可视化（Neo4j Browser）')

heading2('5.1  Schema 结构图（本体全览，最轻量）')
body('显示所有节点类型和关系类型，无需加载实例数据，适合架构演示和 Ontology 核对。')
code_block('CALL db.schema.visualization();')
note('在 Browser 中点击右上角 Graph 图标切换到图形视图，可看到完整本体结构。')

heading2('5.2  全网络实例关系图')
body('加载所有节点和关系，建议 LIMIT 300 以内保持流畅。')
code_block(
    'MATCH (n)-[r]->(m)\n'
    'RETURN n, r, m\n'
    'LIMIT 300;'
)
note('在 Browser 图形视图中可拖拽节点、单击查看属性、双击展开邻居节点。')

heading2('5.3  FG 批次子图（成品库存网络）')
body('聚焦成品产品 → 批次 → 库存快照三层关系网络：')
code_block(
    "MATCH path = (p:Product)<-[:BELONGS_TO_PRODUCT]-(b:Batch {sourceType: 'FG'})\n"
    "             <-[:FOR_BATCH]-(inv:InventorySnapshot)\n"
    "RETURN path\n"
    "LIMIT 100;"
)

heading2('5.4  异常关系链（ExceptionCase 为中心）')
body('以 ExceptionCase 为中心，展开完整触发链：规则 → 异常 → 批次 → 产品 → 数据源。')
code_block(
    'MATCH path = (r:Rule)<-[:TRIGGERED_BY]-(exc:ExceptionCase)\n'
    '             -[:ABOUT]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)\n'
    'RETURN path;'
)

heading2('5.5  节点着色建议')
body('在 Browser 左侧面板点击各节点标签，分配颜色以区分节点类型：')
table = doc.add_table(rows=1, cols=3)
table.style = 'Table Grid'
hdr = table.rows[0].cells
for i, h in enumerate(['节点类型', '推荐颜色', '含义']):
    hdr[i].text = h
    hdr[i].paragraphs[0].runs[0].font.bold = True
    hdr[i].paragraphs[0].runs[0].font.size = Pt(10)
rows_data = [
    ('Product',            '蓝色',  '成品 SKU'),
    ('Batch',              '橙色',  '成品 / 原料批次'),
    ('InventorySnapshot',  '青色',  '库存快照'),
    ('ExceptionCase',      '红色',  '风险异常'),
    ('Rule',               '紫色',  '规则定义'),
    ('Material',           '绿色',  '原料 / 包材'),
    ('SourceFile',         '灰色',  '来源 Excel 文件'),
    ('DailyPlan',          '黄色',  '每日生产计划'),
]
for r in rows_data:
    row = table.add_row()
    for i, val in enumerate(r):
        row.cells[i].text = val
        row.cells[i].paragraphs[0].runs[0].font.size = Pt(9.5)
divider()

# ════════════════════════════════════════════════
# 六、连接命令参考
# ════════════════════════════════════════════════
heading1('六、cypher-shell 快速连接参考')
body('以下命令在 PowerShell 中使用 cmd /c 方式执行，避免 PowerShell 转义问题：')
code_block(
    'cd /d "C:\\Program Files\\Neo4j Desktop 2\\resources\\offline\\\n'
    '       dbmss\\neo4j-enterprise-2026.01.4\\bin"\n\n'
    '# 运行单条查询\n'
    'cypher-shell.bat -u neo4j -p <YOUR_PASSWORD> --format plain -d neo4j "<Cypher语句>"\n\n'
    '# 导入 .cypher 文件\n'
    'cypher-shell.bat -u neo4j -p <YOUR_PASSWORD> --file "<文件路径.cypher>"\n\n'
    '# 清空数据库（重新导入前使用）\n'
    'cypher-shell.bat -u neo4j -p <YOUR_PASSWORD> --format plain -d neo4j\n'
    '                 "MATCH (n) DETACH DELETE n;"'
)
note('Neo4j Browser 地址：http://localhost:7474  |  用户名：neo4j  |  密码：<YOUR_PASSWORD>')

# ── Save ──
out = os.path.join(os.path.dirname(__file__), 'PCC_ESS_Neo4j_查询手册.docx')
doc.save(out)
print('Saved:', out)
