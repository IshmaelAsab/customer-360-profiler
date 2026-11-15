"""Shared styling helpers for the solution's Word documents (red / grey corporate theme).

Palette: primary red E60000, dark grey 4A4D4E, ink 25282B, light grey F2F2F2,
secondary turquoise 007C92 (positive), aqua 00B0CA, aubergine 5E2750, yellow FECB00.
"""
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor, Cm

RED = "E60000"
DARK = "4A4D4E"
INK = "25282B"
LIGHT = "F2F2F2"
MID = "BEBEBE"
TINT = "FDEAEA"
TEAL = "007C92"
AQUA = "00B0CA"
FONT = "Arial"


def rgb(hex_):
    return RGBColor.from_string(hex_)


def _set_fonts(style):
    style.font.name = FONT
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for a in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(a), FONT)
    for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if rfonts.get(qn(a)) is not None:
            del rfonts.attrib[qn(a)]


def new_document():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.0)
    sec.top_margin, sec.bottom_margin = Cm(2.2), Cm(2.0)

    st = doc.styles
    normal = st["Normal"]
    _set_fonts(normal)
    normal.font.size = Pt(10)
    normal.font.color.rgb = rgb(INK)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.15

    specs = {
        "Title": (28, RED, 0, 6),
        "Heading 1": (18, RED, 18, 8),
        "Heading 2": (13, DARK, 12, 4),
        "Heading 3": (11, INK, 8, 3),
    }
    for name, (size, color, before, after) in specs.items():
        s = st[name]
        _set_fonts(s)
        s.font.size = Pt(size)
        s.font.bold = True
        s.font.italic = False
        s.font.color.rgb = rgb(color)
        s.paragraph_format.space_before = Pt(before)
        s.paragraph_format.space_after = Pt(after)
        s.paragraph_format.keep_with_next = True
    st["Heading 1"].paragraph_format.page_break_before = True
    for name in ("List Bullet", "List Number", "Caption"):
        _set_fonts(st[name])
    st["Caption"].font.size = Pt(8.5)
    st["Caption"].font.color.rgb = rgb(DARK)
    st["Caption"].font.bold = False
    st["Caption"].font.italic = True
    return doc


def shade(cell, hex_):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_)
    tcpr.append(shd)


def cell_margins(table, top=50, bottom=50, left=80, right=80):
    tblpr = table._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for k, v in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        e = OxmlElement(f"w:{k}")
        e.set(qn("w:w"), str(v))
        e.set(qn("w:type"), "dxa")
        mar.append(e)
    tblpr.append(mar)


def borders(table, color=MID, size=4):
    tblpr = table._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), str(size))
        e.set(qn("w:color"), color)
        b.append(e)
    tblpr.append(b)


def repeat_header(row):
    trpr = row._tr.get_or_add_trPr()
    e = OxmlElement("w:tblHeader")
    e.set(qn("w:val"), "true")
    trpr.append(e)


def no_split(row):
    trpr = row._tr.get_or_add_trPr()
    e = OxmlElement("w:cantSplit")
    e.set(qn("w:val"), "true")
    trpr.append(e)


def _write_cell(cell, text, size=8.5, bold=False, color=INK, align=None):
    cell.text = ""
    lines = str(text).split("\n")
    p = cell.paragraphs[0]
    for i, line in enumerate(lines):
        if i:
            p = cell.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.0
        if align:
            p.alignment = align
        r = p.add_run(line)
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.color.rgb = rgb(color)


def fix_widths(t, widths_cm):
    """Set grid, table and cell widths so Word and LibreOffice honour them."""
    tblpr = t._tbl.tblPr
    tw = tblpr.find(qn("w:tblW"))
    if tw is None:
        tw = OxmlElement("w:tblW")
        tblpr.append(tw)
    tw.set(qn("w:w"), str(int(sum(widths_cm) * 567)))
    tw.set(qn("w:type"), "dxa")
    lay = OxmlElement("w:tblLayout")
    lay.set(qn("w:type"), "fixed")
    tblpr.append(lay)
    for i, col in enumerate(t.columns):
        col.width = Cm(widths_cm[i])
    for row in t.rows:
        for i, w in enumerate(widths_cm):
            row.cells[i].width = Cm(w)


def table(doc, header, rows, widths_cm, size=8.5, header_fill=RED, zebra=True, bold_first=False):
    t = doc.add_table(rows=1, cols=len(header))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    borders(t)
    cell_margins(t)
    hdr = t.rows[0]
    repeat_header(hdr)
    for i, h in enumerate(header):
        c = hdr.cells[i]
        shade(c, header_fill)
        _write_cell(c, h, size=size, bold=True, color="FFFFFF")
    for ri, row in enumerate(rows):
        r = t.add_row()
        no_split(r)
        for i, v in enumerate(row):
            c = r.cells[i]
            if zebra and ri % 2 == 1:
                shade(c, LIGHT)
            _write_cell(c, v, size=size, bold=(bold_first and i == 0))
    fix_widths(t, widths_cm)
    for row in t.rows[:2]:  # keep header with the first data row
        for c in row.cells:
            for p in c.paragraphs:
                p.paragraph_format.keep_with_next = True
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def kv_table(doc, rows, widths_cm=(4.5, 12.5), size=9):
    t = doc.add_table(rows=0, cols=2)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    borders(t)
    cell_margins(t)
    for k, v in rows:
        r = t.add_row()
        no_split(r)
        shade(r.cells[0], LIGHT)
        _write_cell(r.cells[0], k, size=size, bold=True, color=DARK)
        _write_cell(r.cells[1], v, size=size)
    fix_widths(t, widths_cm)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def h(doc, text, level=1):
    return doc.add_heading(text, level=level)


def para(doc, text, bold_lead=None, size=None, italic=False, color=None, after=6):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(after)
    if bold_lead:
        r = p.add_run(bold_lead + " ")
        r.bold = True
        if size:
            r.font.size = Pt(size)
    r = p.add_run(text)
    r.italic = italic
    if size:
        r.font.size = Pt(size)
    if color:
        r.font.color.rgb = rgb(color)
    return p


def bullets(doc, items, style="List Bullet"):
    for it in items:
        p = doc.add_paragraph(style=style)
        p.paragraph_format.space_after = Pt(2)
        if isinstance(it, tuple):
            r = p.add_run(it[0] + " ")
            r.bold = True
            p.add_run(it[1])
        else:
            p.add_run(it)


def callout(doc, title, text, fill=TINT, bar=RED):
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    c = t.rows[0].cells[0]
    shade(c, fill)
    tcpr = c._tc.get_or_add_tcPr()
    b = OxmlElement("w:tcBorders")
    for edge in ("top", "bottom", "right"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "nil")
        b.append(e)
    e = OxmlElement("w:left")
    e.set(qn("w:val"), "single")
    e.set(qn("w:sz"), "36")
    e.set(qn("w:color"), bar)
    b.append(e)
    tcpr.append(b)
    cell_margins(t, 100, 100, 160, 160)
    c.text = ""
    p = c.paragraphs[0]
    r = p.add_run(title)
    r.bold = True
    r.font.color.rgb = rgb(bar)
    r.font.size = Pt(10)
    for line in (text if isinstance(text, list) else [text]):
        p2 = c.add_paragraph()
        p2.paragraph_format.space_after = Pt(2)
        r2 = p2.add_run(line)
        r2.font.size = Pt(9.5)
    fix_widths(t, [17])
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def figure(doc, path, width_cm, caption):
    doc.add_picture(str(path), width=Cm(width_cm))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = doc.add_paragraph(style="Caption")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("Figure ")
    _field(p, "SEQ Figure \\* ARABIC", "1")
    p.add_run(". " + caption)


def _field(paragraph, instr, placeholder=""):
    r = paragraph.add_run()
    b = OxmlElement("w:fldChar")
    b.set(qn("w:fldCharType"), "begin")
    r._r.append(b)
    r2 = paragraph.add_run()
    t = OxmlElement("w:instrText")
    t.set(qn("xml:space"), "preserve")
    t.text = f" {instr} "
    r2._r.append(t)
    r3 = paragraph.add_run()
    s = OxmlElement("w:fldChar")
    s.set(qn("w:fldCharType"), "separate")
    r3._r.append(s)
    paragraph.add_run(placeholder)
    r4 = paragraph.add_run()
    e = OxmlElement("w:fldChar")
    e.set(qn("w:fldCharType"), "end")
    r4._r.append(e)


def toc(doc, levels="1-2"):
    p = doc.add_paragraph()
    _field(p, f'TOC \\o "{levels}" \\h \\z \\u', "Right-click and choose Update Field to build the table of contents.")


def page_break(doc):
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def header_footer(doc, left_text, right_text):
    doc.sections[0].different_first_page_header_footer = True
    for sec in doc.sections[1:]:
        sec.header.is_linked_to_previous = True
        sec.footer.is_linked_to_previous = True
    for sec in doc.sections[:1]:
        hp = sec.header.paragraphs[0]
        hp.text = ""
        r = hp.add_run(left_text)
        r.font.size = Pt(8)
        r.font.color.rgb = rgb(DARK)
        r.bold = True
        hp.add_run("\t\t")
        r2 = hp.add_run(right_text)
        r2.font.size = Pt(8)
        r2.font.color.rgb = rgb(DARK)
        pbdr = OxmlElement("w:pBdr")
        bt = OxmlElement("w:bottom")
        bt.set(qn("w:val"), "single")
        bt.set(qn("w:sz"), "12")
        bt.set(qn("w:color"), RED)
        pbdr.append(bt)
        hp._p.get_or_add_pPr().append(pbdr)
        fp = sec.footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r = fp.add_run("Page ")
        r.font.size = Pt(8)
        _field(fp, "PAGE", "1")
        for run in fp.runs:
            run.font.size = Pt(8)
            run.font.color.rgb = rgb(DARK)


def cover(doc, title, subtitle, meta_rows):
    band = doc.add_table(rows=1, cols=1)
    c = band.rows[0].cells[0]
    shade(c, RED)
    cell_margins(band, 500, 500, 400, 400)
    c.text = ""
    p = c.paragraphs[0]
    r = p.add_run(title)
    r.font.size = Pt(30)
    r.bold = True
    r.font.color.rgb = rgb("FFFFFF")
    p2 = c.add_paragraph()
    r2 = p2.add_run(subtitle)
    r2.font.size = Pt(14)
    r2.font.color.rgb = rgb("FFFFFF")
    fix_widths(band, [17])
    for _ in range(3):
        doc.add_paragraph()
    kv_table(doc, meta_rows, widths_cm=(5, 12), size=10)


def landscape_section(doc):
    from docx.enum.section import WD_SECTION
    sec = doc.add_section(WD_SECTION.NEW_PAGE)
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = Cm(29.7), Cm(21.0)
    sec.left_margin = sec.right_margin = Cm(1.8)
    return sec


def portrait_section(doc):
    from docx.enum.section import WD_SECTION
    sec = doc.add_section(WD_SECTION.NEW_PAGE)
    sec.orientation = WD_ORIENT.PORTRAIT
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.0)
    return sec
