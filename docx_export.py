#!/usr/bin/env python3
"""Convert a blog post (Markdown + local images) into a styled .docx file."""

from __future__ import annotations

import io
import re
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH

CJK_FONT = "Microsoft YaHei"
MONO_FONT = "Consolas"
INK = RGBColor(0x1D, 0x1D, 0x1F)
SECONDARY = RGBColor(0x51, 0x51, 0x54)
MUTED = RGBColor(0x86, 0x86, 0x8B)
ACCENT = RGBColor(0x00, 0x71, 0xE3)


def _set_run_font(run, font_name: str = CJK_FONT, size_pt: float | None = None, color=None, bold=None, italic=None):
    run.font.name = font_name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), font_name)
    rfonts.set(qn("w:hAnsi"), font_name)
    rfonts.set(qn("w:eastAsia"), CJK_FONT if font_name == MONO_FONT else font_name)
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if color is not None:
        run.font.color.rgb = color
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


def _shade_paragraph(paragraph, fill_hex: str, left_border_hex: str | None = None):
    ppr = paragraph._p.get_or_add_pPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    ppr.append(shd)
    if left_border_hex:
        pbdr = parse_xml(
            f'<w:pBdr {nsdecls("w")}>'
            f'  <w:left w:val="single" w:sz="18" w:space="8" w:color="{left_border_hex}"/>'
            f"</w:pBdr>"
        )
        ppr.append(pbdr)


def _shade_cell(cell, fill_hex: str):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_pr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def _add_inline_runs(paragraph, text: str, base_size: float = 10.5, base_color=INK):
    """Parse simple inline Markdown (**bold**, `code`, [label](url), *italic*)."""
    pattern = re.compile(r"(`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\)|(?<!\*)\*[^*]+\*(?!\*))")
    pos = 0
    for m in pattern.finditer(text):
        if m.start() > pos:
            r = paragraph.add_run(text[pos : m.start()])
            _set_run_font(r, CJK_FONT, base_size, base_color)
        tok = m.group(0)
        if tok.startswith("`") and tok.endswith("`"):
            r = paragraph.add_run(tok[1:-1])
            _set_run_font(r, MONO_FONT, base_size - 0.8, INK)
            rpr = r._element.get_or_add_rPr()
            rpr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="F2F2F7"/>'))
        elif tok.startswith("**") and tok.endswith("**"):
            r = paragraph.add_run(tok[2:-2])
            _set_run_font(r, CJK_FONT, base_size, base_color, bold=True)
        elif tok.startswith("["):
            lm = re.match(r"\[([^\]]+)\]\(([^)]+)\)", tok)
            if lm:
                label, url = lm.group(1), lm.group(2)
                r = paragraph.add_run(label)
                _set_run_font(r, CJK_FONT, base_size, ACCENT)
                if url.startswith(("http://", "https://")):
                    u = paragraph.add_run(f" ({url})")
                    _set_run_font(u, MONO_FONT, base_size - 2.0, MUTED)
            else:
                r = paragraph.add_run(tok)
                _set_run_font(r, CJK_FONT, base_size, base_color)
        elif tok.startswith("*") and tok.endswith("*"):
            r = paragraph.add_run(tok[1:-1])
            _set_run_font(r, CJK_FONT, base_size, SECONDARY, italic=True)
        pos = m.end()
    if pos < len(text):
        r = paragraph.add_run(text[pos:])
        _set_run_font(r, CJK_FONT, base_size, base_color)


def _add_table(doc: Document, headers: list[str], rows: list[list[str]]):
    col_count = max(len(headers), max((len(r) for r in rows), default=0))
    if col_count == 0:
        return
    table = doc.add_table(rows=1 + len(rows), cols=col_count)
    table.style = "Table Grid"
    for c_idx in range(col_count):
        cell = table.rows[0].cells[c_idx]
        _shade_cell(cell, "F5F5F7")
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(3)
        p.paragraph_format.space_after = Pt(3)
        if c_idx < len(headers):
            _add_inline_runs(p, headers[c_idx], base_size=9.5, base_color=INK)
            for run in p.runs:
                run.bold = True
    for r_idx, row in enumerate(rows, start=1):
        for c_idx in range(col_count):
            cell = table.rows[r_idx].cells[c_idx]
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(3)
            p.paragraph_format.space_after = Pt(3)
            if c_idx < len(row):
                _add_inline_runs(p, row[c_idx], base_size=9.5, base_color=SECONDARY)
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(4)


def build_post_docx_bytes(post: dict, cfg: dict, root_dir: Path) -> bytes:
    """Render a loaded post dict to .docx bytes."""
    doc = Document()

    # Clean generous page margins
    for section in doc.sections:
        section.top_margin = Inches(0.85)
        section.bottom_margin = Inches(0.8)
        section.left_margin = Inches(0.85)
        section.right_margin = Inches(0.85)

    # Default Normal style font
    normal = doc.styles["Normal"]
    normal.font.name = CJK_FONT
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = INK

    # Title
    p_title = doc.add_paragraph()
    p_title.paragraph_format.space_before = Pt(0)
    p_title.paragraph_format.space_after = Pt(6)
    rt = p_title.add_run(post["title"])
    _set_run_font(rt, CJK_FONT, 20, INK, bold=True)

    # Metadata line
    meta_parts = [post["date"], f"约 {post['read_min']} 分钟阅读"]
    if post.get("tags"):
        meta_parts.append(" / ".join(f"#{t}" for t in post["tags"]))
    p_meta = doc.add_paragraph()
    p_meta.paragraph_format.space_after = Pt(6)
    rm = p_meta.add_run("  ·  ".join(meta_parts))
    _set_run_font(rm, CJK_FONT, 9.5, MUTED)

    if post.get("summary"):
        p_sum = doc.add_paragraph()
        p_sum.paragraph_format.space_after = Pt(10)
        p_sum.paragraph_format.line_spacing = 1.45
        rs = p_sum.add_run(post["summary"])
        _set_run_font(rs, CJK_FONT, 10.5, SECONDARY)

    # Subtle divider under header
    p_rule = doc.add_paragraph()
    p_rule.paragraph_format.space_after = Pt(12)
    ppr = p_rule._p.get_or_add_pPr()
    ppr.append(parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="6" w:space="1" w:color="E5E5EA"/></w:pBdr>'))

    lines = post["body_md"].replace("\r\n", "\n").split("\n")
    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue

        # Fenced code block
        fence = re.match(r"^```([\w+-]*)\s*$", line)
        if fence:
            lang = fence.group(1)
            buf: list[str] = []
            i += 1
            while i < n and not re.match(r"^```\s*$", lines[i]):
                buf.append(lines[i])
                i += 1
            i += 1
            p_code = doc.add_paragraph()
            p_code.paragraph_format.space_before = Pt(4)
            p_code.paragraph_format.space_after = Pt(10)
            p_code.paragraph_format.left_indent = Inches(0.12)
            p_code.paragraph_format.right_indent = Inches(0.12)
            p_code.paragraph_format.line_spacing = 1.25
            _shade_paragraph(p_code, "F5F5F7")
            if lang:
                rl = p_code.add_run(f"[{lang}]\n")
                _set_run_font(rl, MONO_FONT, 8, MUTED)
            rc = p_code.add_run("\n".join(buf))
            _set_run_font(rc, MONO_FONT, 9, INK)
            continue

        # Horizontal rule
        if re.match(r"^(?:---+|\*\*\*+|___+)\s*$", line):
            p_hr = doc.add_paragraph()
            p_hr.paragraph_format.space_before = Pt(6)
            p_hr.paragraph_format.space_after = Pt(10)
            p_hr._p.get_or_add_pPr().append(
                parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="4" w:space="1" w:color="E5E5EA"/></w:pBdr>')
            )
            i += 1
            continue

        # Heading
        hm = re.match(r"^(#{1,6})\s+(.*)$", line)
        if hm:
            lvl = min(len(hm.group(1)), 4)
            size_map = {1: 16, 2: 14, 3: 12, 4: 11}
            p_h = doc.add_paragraph()
            p_h.paragraph_format.space_before = Pt(14 if lvl <= 2 else 10)
            p_h.paragraph_format.space_after = Pt(6)
            _add_inline_runs(p_h, hm.group(2).strip(), base_size=size_map[lvl], base_color=INK)
            for run in p_h.runs:
                run.bold = True
            i += 1
            continue

        # Standalone image ![alt](path)
        im = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$", line.strip())
        if im:
            alt, raw_src = im.group(1).strip(), im.group(2).strip()
            img_path = None
            if raw_src.startswith("/"):
                candidate = (root_dir / raw_src.lstrip("/")).resolve()
                if candidate.is_relative_to(root_dir.resolve()) and candidate.is_file():
                    img_path = candidate
            if img_path is not None:
                p_img = doc.add_paragraph()
                p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_img.paragraph_format.space_before = Pt(8)
                p_img.paragraph_format.space_after = Pt(3)
                p_img.add_run().add_picture(str(img_path), width=Inches(5.8))
            elif alt:
                p_miss = doc.add_paragraph()
                r = p_miss.add_run(f"[图片：{alt}]")
                _set_run_font(r, CJK_FONT, 9.5, MUTED, italic=True)
            i += 1
            continue

        # Blockquote
        if line.lstrip().startswith(">"):
            q_lines: list[str] = []
            while i < n and lines[i].lstrip().startswith(">"):
                q_lines.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            p_q = doc.add_paragraph()
            p_q.paragraph_format.left_indent = Inches(0.22)
            p_q.paragraph_format.space_before = Pt(4)
            p_q.paragraph_format.space_after = Pt(8)
            p_q.paragraph_format.line_spacing = 1.45
            _shade_paragraph(p_q, "FAFAFC", left_border_hex="D2D2D7")
            _add_inline_runs(p_q, " ".join(x.strip() for x in q_lines if x.strip()), base_size=10, base_color=SECONDARY)
            continue

        # Table
        if "|" in line and i + 1 < n and re.match(r"^\s*\|?[\s:|-]+\|[\s:|-]*$", lines[i + 1]):
            def split_row(row: str) -> list[str]:
                return [c.strip() for c in row.strip().strip("|").split("|")]

            headers = split_row(line)
            i += 2
            rows: list[list[str]] = []
            while i < n and "|" in lines[i] and lines[i].strip():
                rows.append(split_row(lines[i]))
                i += 1
            _add_table(doc, headers, rows)
            continue

        # Unordered list
        if re.match(r"^\s*[-*+]\s+", line):
            while i < n and re.match(r"^\s*[-*+]\s+", lines[i]):
                item_text = re.sub(r"^\s*[-*+]\s+", "", lines[i])
                p_li = doc.add_paragraph()
                p_li.paragraph_format.left_indent = Inches(0.28)
                p_li.paragraph_format.first_line_indent = Inches(-0.14)
                p_li.paragraph_format.space_after = Pt(3)
                p_li.paragraph_format.line_spacing = 1.45
                bullet = p_li.add_run("•  ")
                _set_run_font(bullet, CJK_FONT, 10.5, MUTED)
                _add_inline_runs(p_li, item_text, base_size=10.5, base_color=INK)
                i += 1
            continue

        # Ordered list
        if re.match(r"^\s*\d+\.\s+", line):
            idx_num = 1
            while i < n and re.match(r"^\s*\d+\.\s+", lines[i]):
                item_text = re.sub(r"^\s*\d+\.\s+", "", lines[i])
                p_li = doc.add_paragraph()
                p_li.paragraph_format.left_indent = Inches(0.28)
                p_li.paragraph_format.first_line_indent = Inches(-0.18)
                p_li.paragraph_format.space_after = Pt(3)
                p_li.paragraph_format.line_spacing = 1.45
                num = p_li.add_run(f"{idx_num}. ")
                _set_run_font(num, CJK_FONT, 10.5, MUTED)
                _add_inline_runs(p_li, item_text, base_size=10.5, base_color=INK)
                i += 1
                idx_num += 1
            continue

        # Caption line (*图：...*)
        cm = re.match(r"^\*([^*]+)\*\s*$", line.strip())
        if cm:
            p_cap = doc.add_paragraph()
            p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_cap.paragraph_format.space_before = Pt(0)
            p_cap.paragraph_format.space_after = Pt(10)
            rcap = p_cap.add_run(cm.group(1).strip())
            _set_run_font(rcap, CJK_FONT, 9, MUTED)
            i += 1
            continue

        # Normal paragraph
        para: list[str] = []
        while (
            i < n
            and lines[i].strip()
            and not lines[i].startswith(("```", "#", ">", "!["))
            and not re.match(r"^(?:---+|\*\*\*+|___+)\s*$", lines[i])
            and not re.match(r"^\s*[-*+]\s+", lines[i])
            and not re.match(r"^\s*\d+\.\s+", lines[i])
        ):
            para.append(lines[i].strip())
            i += 1
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(7)
        p.paragraph_format.line_spacing = 1.55
        _add_inline_runs(p, " ".join(para), base_size=10.5, base_color=INK)

    # Footer source link
    source_url = f"{cfg['url'].rstrip('/')}{post['url']}"
    p_foot = doc.add_paragraph()
    p_foot.paragraph_format.space_before = Pt(18)
    p_foot._p.get_or_add_pPr().append(
        parse_xml(f'<w:pBdr {nsdecls("w")}><w:top w:val="single" w:sz="4" w:space="6" w:color="E5E5EA"/></w:pBdr>')
    )
    rf = p_foot.add_run(f"原文链接：{source_url}")
    _set_run_font(rf, CJK_FONT, 9, MUTED)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
