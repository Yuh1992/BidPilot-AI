"""Extract ordered text blocks. Coordinates refer to the original file."""

from pathlib import Path
from zipfile import BadZipFile, ZipFile

import pdfplumber
from docx import Document
from docx.text.paragraph import Paragraph

MIME = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
PARSER_VERSION = "m01.1"


def validate(path: Path, suffix: str):
    if suffix == ".pdf":
        with path.open("rb") as stream:
            if not stream.read(5) == b"%PDF-":
                raise ValueError
    elif suffix == ".docx":
        try:
            with ZipFile(path) as package:
                entries = package.infolist()
                if len(entries) > 5000 or sum(i.file_size for i in entries) > 200 * 1024 * 1024:
                    raise ValueError
                if not {"[Content_Types].xml", "word/document.xml"} <= set(package.namelist()):
                    raise ValueError
                if any(
                    i.flag_bits & 1 or i.filename.lower().endswith("vbaproject.bin")
                    for i in entries
                ):
                    raise ValueError
        except BadZipFile as exc:
            raise ValueError from exc
    else:
        raise ValueError


def word_blocks(path, gaps):
    doc = Document(path)
    paragraph = table = 0
    headings = []
    if doc.inline_shapes:
        gaps.append({"reason": "图片内容未识别，请核对原件"})
    for item in doc.iter_inner_content():
        if isinstance(item, Paragraph):
            paragraph += 1
            content = item.text
            style = item.style.name if item.style else ""
            if style.startswith("Heading ") and style[8:].isdigit():
                headings = headings[: int(style[8:]) - 1] + [content]
            if content.strip():
                yield content, {"paragraph": paragraph, "section_path": headings}
            continue
        table += 1
        for row_no, row in enumerate(item.rows, 1):
            for col, cell in enumerate(row.cells, 1 + row.grid_cols_before):
                loc = {"table": table, "row": row_no, "column": col, "section_path": headings}
                if cell.tables:
                    gaps.append({**loc, "reason": "嵌套表格待核对"})
                for n, p in enumerate(cell.paragraphs, 1):
                    if p.text.strip():
                        yield p.text, {**loc, "cell_paragraph": n}


def pdf_blocks(path, gaps):
    with pdfplumber.open(path) as pdf:
        for n, page in enumerate(pdf.pages, 1):
            try:
                lines = page.extract_text_lines(return_chars=False)
                readable = [line for line in lines if line["text"].strip()]
                if not readable:
                    gaps.append({"page": n, "reason": "无可提取文本，可能为空白或扫描页"})
                elif page.images:
                    gaps.append({"page": n, "reason": "已提取页面文字，图片内容需人工核对"})
                for line in readable:
                    yield (
                        line["text"],
                        {"page": n, "bbox": [line[k] for k in ("x0", "top", "x1", "bottom")]},
                    )
            except Exception:
                gaps.append({"page": n, "reason": "页面解析失败"})
            finally:
                page.close()


def extract(path: Path):
    gaps = []
    reader = word_blocks if path.suffix == ".docx" else pdf_blocks
    blocks = []
    for content, locator in reader(path, gaps):
        if "\x00" in content:
            gaps.append({**locator, "reason": "包含不可读字符"})
            content = content.replace("\x00", "�")
        blocks.append({"ordinal": len(blocks) + 1, "content": content, "locator": locator})
    if not blocks and not gaps:
        gaps.append({"reason": "文件无可用文本"})
    return blocks, gaps
