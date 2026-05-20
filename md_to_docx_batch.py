"""Batch convert multiple .md files to .docx using the same renderer as md_to_docx.py."""
from pathlib import Path
import re
import sys

from docx import Document
from docx.shared import Pt, RGBColor, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

ROOT = Path(__file__).parent

PAIRS = [
    (ROOT / "PCC_ESS_Agent_产品说明书.md",   ROOT / "PCC_ESS_Agent_产品说明书.docx"),
    (ROOT / "PCC_ESS_Agent_使用手册.md",      ROOT / "PCC_ESS_Agent_使用手册.docx"),
    (ROOT / "PCC_ESS_Neo4j_查询手册.md",     ROOT / "PCC_ESS_Neo4j_查询手册.docx"),
]


def make_doc(src: Path, dst: Path):
    doc = Document()

    def style_eastasia(style_obj):
        rpr = style_obj.element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = OxmlElement("w:rFonts")
            rpr.append(rfonts)
        rfonts.set(qn("w:eastAsia"), "微软雅黑")

    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)
    style_eastasia(style)
    for hname in ("Heading 1", "Heading 2", "Heading 3"):
        hs = doc.styles[hname]
        hs.font.name = "Calibri"
        style_eastasia(hs)

    def shade(cell, color):
        tc_pr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:fill"), color)
        tc_pr.append(shd)

    def add_code_block(text):
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.4)
        run = p.add_run(text)
        run.font.name = "Consolas"
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor(0x1F, 0x2E, 0x3E)
        p_pr = p._p.get_or_add_pPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:fill"), "F4F6F8")
        p_pr.append(shd)

    def set_cjk(run):
        run.font.name = run.font.name or "Calibri"
        rpr = run._element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = OxmlElement("w:rFonts")
            rpr.append(rfonts)
        rfonts.set(qn("w:eastAsia"), "微软雅黑")

    def add_table_from_md(lines):
        rows = [ln for ln in lines if ln.strip().startswith("|")]
        if len(rows) < 2:
            return
        header = [c.strip() for c in rows[0].strip().strip("|").split("|")]
        body = []
        for r in rows[2:]:
            body.append([c.strip() for c in r.strip().strip("|").split("|")])
        table = doc.add_table(rows=1 + len(body), cols=len(header))
        table.style = "Light Grid Accent 1"
        for j, h in enumerate(header):
            cell = table.rows[0].cells[j]
            cell.text = ""
            run = cell.paragraphs[0].add_run(h)
            run.bold = True
            run.font.size = Pt(10)
            set_cjk(run)
            shade(cell, "D9E7F3")
        for i, row in enumerate(body, start=1):
            for j, cell_text in enumerate(row):
                if j >= len(header):
                    continue
                cell = table.rows[i].cells[j]
                cell.text = ""
                txt = re.sub(r"`([^`]+)`", r"\1", cell_text)
                run = cell.paragraphs[0].add_run(txt)
                run.font.size = Pt(9.5)
                set_cjk(run)

    def add_inline(paragraph, text):
        tokens = re.split(r"(\*\*[^*]+\*\*|`[^`]+`)", text)
        for tok in tokens:
            if not tok:
                continue
            if tok.startswith("**") and tok.endswith("**"):
                r = paragraph.add_run(tok[2:-2]); r.bold = True
            elif tok.startswith("`") and tok.endswith("`"):
                r = paragraph.add_run(tok[1:-1])
                r.font.name = "Consolas"
                r.font.size = Pt(9.5)
                r.font.color.rgb = RGBColor(0xC0, 0x39, 0x2B)
            else:
                r = paragraph.add_run(tok)
            set_cjk(r)

    md_text = src.read_text(encoding="utf-8")
    lines = md_text.splitlines()
    i = 0
    in_code = False
    code_buf: list[str] = []

    while i < len(lines):
        line = lines[i]

        if line.strip().startswith("```"):
            if in_code:
                add_code_block("\n".join(code_buf))
                code_buf = []
                in_code = False
            else:
                in_code = True
            i += 1
            continue
        if in_code:
            code_buf.append(line)
            i += 1
            continue

        if line.lstrip().startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s\-:|]+\|$", lines[i + 1].strip()):
            tbl: list[str] = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                tbl.append(lines[i])
                i += 1
            add_table_from_md(tbl)
            continue

        m = re.match(r"^(#{1,3})\s+(.*)$", line)
        if m:
            level = len(m.group(1))
            h = doc.add_heading(level=level)
            r = h.add_run(m.group(2).strip())
            set_cjk(r)
            i += 1
            continue

        if re.match(r"^-{3,}$", line.strip()):
            doc.add_paragraph("—" * 40).alignment = WD_ALIGN_PARAGRAPH.CENTER
            i += 1
            continue

        if line.startswith(">"):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.5)
            add_inline(p, line.lstrip("> ").strip())
            if p.runs:
                p.runs[0].italic = True
            i += 1
            continue

        if re.match(r"^[\-\*]\s+", line):
            p = doc.add_paragraph(style="List Bullet")
            add_inline(p, re.sub(r"^[\-\*]\s+", "", line))
            i += 1
            continue
        if re.match(r"^\d+\.\s+", line):
            p = doc.add_paragraph(style="List Number")
            add_inline(p, re.sub(r"^\d+\.\s+", "", line))
            i += 1
            continue

        if not line.strip():
            i += 1
            continue

        p = doc.add_paragraph()
        add_inline(p, line)
        i += 1

    doc.save(dst)
    print(f"  ✓ {dst.name}  ({dst.stat().st_size // 1024} KB)")


for src, dst in PAIRS:
    if not src.exists():
        print(f"  ✗ 源文件不存在: {src.name}")
        continue
    print(f"  转换 {src.name} ...")
    try:
        make_doc(src, dst)
    except Exception as e:
        print(f"  ✗ 失败: {e}", file=sys.stderr)

print("完成。")
