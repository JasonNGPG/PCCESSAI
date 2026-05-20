import io
import json
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET


ROOT = Path(os.environ.get("PCCESS_ROOT", r"C:\PCCESS"))
DOCX_PATH = ROOT / "PCC ESS_Agent_会议听录.docx"
INPUT_DIR = ROOT / "Input"
PASSWORD = os.environ.get("EXCEL_PASSWORD", "changeme")


def read_docx_text(path: Path):
    with zipfile.ZipFile(path) as zf:
        data = zf.read("word/document.xml")
    root = ET.fromstring(data)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    parts = []
    for para in root.findall(".//w:p", ns):
        texts = [node.text for node in para.findall(".//w:t", ns) if node.text]
        if texts:
            parts.append("".join(texts))
    text = "\n".join(parts).strip()
    return {
        "success": True,
        "preview": text[:1200],
        "chars": len(text),
    }


def load_workbook_any(path: Path):
    try:
        import openpyxl
    except Exception as exc:
        return None, None, f"openpyxl import failed: {exc}"

    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        return wb, False, None
    except Exception as plain_exc:
        try:
            import msoffcrypto
        except Exception as crypto_exc:
            return None, None, f"plain open failed: {plain_exc}; msoffcrypto import failed: {crypto_exc}"

        try:
            with path.open("rb") as fh:
                office = msoffcrypto.OfficeFile(fh)
                encrypted = office.is_encrypted()
                if not encrypted:
                    return None, None, f"plain open failed: {plain_exc}; workbook not encrypted"
                office.load_key(password=PASSWORD)
                decrypted = io.BytesIO()
                office.decrypt(decrypted)
            decrypted.seek(0)
            wb = openpyxl.load_workbook(decrypted, read_only=True, data_only=True)
            return wb, True, None
        except Exception as enc_exc:
            return None, None, f"plain open failed: {plain_exc}; encrypted open failed: {enc_exc}"


def summarize_sheet(ws):
    rows = []
    non_empty_rows = 0
    for row in ws.iter_rows(values_only=True):
        values = list(row)
        if any(v not in (None, "") for v in values):
            non_empty_rows += 1
            rows.append(values[:8])
            if len(rows) >= 5:
                break

    samples = []
    for row in rows:
        formatted = []
        for value in row:
            if value is None:
                formatted.append("")
            else:
                text = str(value).replace("\n", " ").strip()
                formatted.append(text[:60])
        samples.append(formatted)

    return {
        "title": ws.title,
        "max_row": getattr(ws, "max_row", None),
        "max_column": getattr(ws, "max_column", None),
        "sample_rows": samples,
        "sampled_non_empty_rows": non_empty_rows,
    }


def read_workbook(path: Path):
    wb, used_password, error = load_workbook_any(path)
    if wb is None:
        return {
            "file": path.name,
            "success": False,
            "error": error,
        }

    try:
        sheets = [summarize_sheet(wb[name]) for name in wb.sheetnames]
        return {
            "file": path.name,
            "success": True,
            "used_password": bool(used_password),
            "sheet_names": list(wb.sheetnames),
            "sheets": sheets,
        }
    finally:
        try:
            wb.close()
        except Exception:
            pass


def main():
    result = {
        "docx": None,
        "workbooks": [],
    }

    try:
        result["docx"] = read_docx_text(DOCX_PATH)
    except Exception as exc:
        result["docx"] = {
            "success": False,
            "error": str(exc),
        }

    for path in sorted(INPUT_DIR.glob("*.xlsx")):
        result["workbooks"].append(read_workbook(path))

    json.dump(result, sys.stdout, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
