"""Word (.docx) register handbook: bitmap + field detail tables."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from regtools.bits import (
    BitSegment,
    bit_range_label,
    bit_segments,
    full_bit_segments,
    register_reset_value,
)
from regtools.branding import (
    AUTHOR,
    BANNER_LINE,
    DO_NOT_EDIT,
    LEGAL_LINE,
    PROJECT_NAME,
)
from regtools.handbook import (
    HANDBOOK_ACCESS_NOTE,
    HANDBOOK_RESERVED_ACCESS,
    handbook_access,
)
from regtools.models import Module, Register

# A4 usable width with 1.5 cm side margins
_CONTENT_W_CM = 18.0
_COLS = 16
_COL_W = Cm(_CONTENT_W_CM / _COLS)

_FONT = "微软雅黑"
_PT_BIT = 7
_PT_NAME = 6.5
_PT_TEXT = 9

_SHADE_HDR = "D9E2F3"
_SHADE_RES = "F2F2F2"

_RES_MARK = "Reserved"
_RES_FUNC = "保留位"
_RES_DESC = "必须保持复位值。"
_RES_BITMAP = "Res."

_H_BITNUM = 220  # twips
_H_FIELD = 380


def docx_filename(module: Module) -> str:
    return f"{module.name.lower()}_regs.docx"


def _apply_rfonts(rFonts) -> None:
    rFonts.set(qn("w:ascii"), _FONT)
    rFonts.set(qn("w:hAnsi"), _FONT)
    rFonts.set(qn("w:eastAsia"), _FONT)
    rFonts.set(qn("w:cs"), _FONT)


def _set_run_font(run, *, size_pt: float, bold: bool = False) -> None:
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.name = _FONT
    _apply_rfonts(run._element.get_or_add_rPr().get_or_add_rFonts())


def _set_document_font(doc: Document) -> None:
    """Default + heading styles: Latin and CJK both 微软雅黑."""
    styles_el = doc.styles.element
    rpr_default = styles_el.find(qn("w:docDefaults"))
    if rpr_default is not None:
        rpr = rpr_default.find(qn("w:rPrDefault"))
        if rpr is not None:
            rPr = rpr.find(qn("w:rPr"))
            if rPr is None:
                rPr = OxmlElement("w:rPr")
                rpr.append(rPr)
            rFonts = rPr.find(qn("w:rFonts"))
            if rFonts is None:
                rFonts = OxmlElement("w:rFonts")
                rPr.insert(0, rFonts)
            _apply_rfonts(rFonts)

    for name in ("Normal", "Title", "Heading 1", "Heading 2"):
        try:
            style = doc.styles[name]
        except KeyError:
            continue
        style.font.name = _FONT
        _apply_rfonts(style.element.get_or_add_rPr().get_or_add_rFonts())


def _replace_child(parent, tag: str, child) -> None:
    for old in list(parent):
        if old.tag == tag:
            parent.remove(old)
    parent.append(child)


def _set_cell_shading(cell, hex_color: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), hex_color)
    shd.set(qn("w:val"), "clear")
    _replace_child(tcPr, qn("w:shd"), shd)


def _set_cell_borders(cell) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for edge in ("top", "left", "bottom", "right"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "000000")
        borders.append(el)
    _replace_child(tcPr, qn("w:tcBorders"), borders)


def _set_row_height(row, twips: int, *, exact: bool = True) -> None:
    trPr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:trHeight")
    el.set(qn("w:val"), str(twips))
    el.set(qn("w:hRule"), "exact" if exact else "atLeast")
    _replace_child(trPr, qn("w:trHeight"), el)


def _set_table_fixed(table) -> None:
    table.autofit = False
    table.allow_autofit = False
    tblPr = table._tbl.tblPr
    if tblPr is None:
        tblPr = OxmlElement("w:tblPr")
        table._tbl.insert(0, tblPr)
    tblW = OxmlElement("w:tblW")
    tblW.set(qn("w:type"), "dxa")
    tblW.set(qn("w:w"), str(int(_CONTENT_W_CM * 567)))
    _replace_child(tblPr, qn("w:tblW"), tblW)
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    _replace_child(tblPr, qn("w:tblLayout"), layout)


def _compact(p, *, before: float = 0, after: float = 2) -> None:
    pf = p.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.line_spacing_rule = WD_LINE_SPACING.SINGLE


def _cell_lines(text: str) -> list[str]:
    """Excel Alt+Enter / IR ``\\n`` → one Word paragraph per non-empty line."""
    lines = [ln.strip() for ln in (text or "").split("\n")]
    return [ln for ln in lines if ln] or [""]


def _set_cell_margins(cell, *, lr_twips: int = 60, tb_twips: int = 40) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for edge, val in (
        ("top", tb_twips),
        ("left", lr_twips),
        ("bottom", tb_twips),
        ("right", lr_twips),
    ):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:w"), str(val))
        el.set(qn("w:type"), "dxa")
        tcMar.append(el)
    _replace_child(tcPr, qn("w:tcMar"), tcMar)


def _set_tr_flag(row, tag: str) -> None:
    trPr = row._tr.get_or_add_trPr()
    el = OxmlElement(tag)
    _replace_child(trPr, qn(tag), el)


def _write_cell(
    cell,
    text: str,
    *,
    size_pt: float,
    bold: bool = False,
    align=WD_ALIGN_PARAGRAPH.CENTER,
    shade: str | None = None,
    valign=WD_CELL_VERTICAL_ALIGNMENT.CENTER,
    para_after: float = 0,
    margins: bool = True,
) -> None:
    cell.text = ""
    cell.vertical_alignment = valign
    lines = _cell_lines(text)
    last = len(lines) - 1
    for i, line in enumerate(lines):
        p = cell.paragraphs[0] if i == 0 else cell.add_paragraph()
        p.alignment = align
        _compact(p, before=0, after=para_after if i < last else 0)
        run = p.add_run(line)
        _set_run_font(run, size_pt=size_pt, bold=bold)
    _set_cell_borders(cell)
    if margins:
        _set_cell_margins(cell)
    if shade:
        _set_cell_shading(cell, shade)


def _merge_h(row, start: int, end: int):
    if end <= start:
        return row.cells[start]
    a = row.cells[start]
    a.merge(row.cells[end])
    return a


def _bitmap_label(seg: BitSegment) -> str:
    if seg.is_reserved:
        return _RES_BITMAP
    assert seg.field is not None
    return seg.field.name


def _fill_bitnum_row(row, *, hi: int, lo: int) -> None:
    for i, bit in enumerate(range(hi, lo - 1, -1)):
        row.cells[i].width = _COL_W
        _write_cell(row.cells[i], str(bit), size_pt=_PT_BIT, bold=True, shade=_SHADE_HDR, margins=False)


def _fill_name_row(row, reg: Register, *, hi: int, lo: int) -> None:
    for i in range(hi - lo + 1):
        row.cells[i].width = _COL_W
    for seg in bit_segments(reg, msb=hi, lsb=lo, data_width=32):
        cell = _merge_h(row, hi - seg.msb, hi - seg.lsb)
        label = _bitmap_label(seg)
        size = _PT_NAME if len(label) <= 10 else 5.5
        shade = _SHADE_RES if seg.is_reserved else None
        _write_cell(cell, label, size_pt=size, shade=shade, margins=False)


def _add_bitmap(doc: Document, reg: Register) -> None:
    """One 4×16 table: [31:16] nums/names then [15:0] nums/names."""
    table = doc.add_table(rows=4, cols=_COLS)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_fixed(table)
    _set_row_height(table.rows[0], _H_BITNUM)
    _set_row_height(table.rows[1], _H_FIELD, exact=False)
    _set_row_height(table.rows[2], _H_BITNUM)
    _set_row_height(table.rows[3], _H_FIELD, exact=False)
    _fill_bitnum_row(table.rows[0], hi=31, lo=16)
    _fill_name_row(table.rows[1], reg, hi=31, lo=16)
    _fill_bitnum_row(table.rows[2], hi=15, lo=0)
    _fill_name_row(table.rows[3], reg, hi=15, lo=0)


_DETAIL_HEADERS = ("位域", "标记", "功能", "说明", "读写")
# 18cm total; 说明 takes the leftover so long Fdescription can wrap.
_DETAIL_WIDTHS = (Cm(1.8), Cm(2.8), Cm(3.2), Cm(8.2), Cm(2.0))
_ALIGN_C = WD_ALIGN_PARAGRAPH.CENTER
_ALIGN_L = WD_ALIGN_PARAGRAPH.LEFT
_DETAIL_ALIGNS = (_ALIGN_C, _ALIGN_C, _ALIGN_L, _ALIGN_L, _ALIGN_C)
_VALIGN_TOP = WD_CELL_VERTICAL_ALIGNMENT.TOP


def _add_detail(doc: Document, reg: Register, data_width: int) -> None:
    segments = full_bit_segments(reg, data_width)
    table = doc.add_table(rows=1 + len(segments), cols=5)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_fixed(table)
    _set_tr_flag(table.rows[0], "w:tblHeader")

    for i, (title, w) in enumerate(zip(_DETAIL_HEADERS, _DETAIL_WIDTHS)):
        table.rows[0].cells[i].width = w
        _write_cell(
            table.rows[0].cells[i], title, size_pt=_PT_TEXT, bold=True, shade=_SHADE_HDR
        )

    for row_i, seg in enumerate(segments, start=1):
        row = table.rows[row_i]
        _set_tr_flag(row, "w:cantSplit")
        for i, w in enumerate(_DETAIL_WIDTHS):
            row.cells[i].width = w
        bit = bit_range_label(seg.msb, seg.lsb)
        if seg.is_reserved:
            vals = (bit, _RES_MARK, _RES_FUNC, _RES_DESC, HANDBOOK_RESERVED_ACCESS)
            shade = _SHADE_RES
        else:
            fld = seg.field
            assert fld is not None
            vals = (
                bit,
                fld.name,
                (fld.function or "").strip() or fld.name,
                (fld.description or "").strip(),
                handbook_access(fld),
            )
            shade = None
        for i, (text, align) in enumerate(zip(vals, _DETAIL_ALIGNS)):
            _write_cell(
                row.cells[i],
                text,
                size_pt=_PT_TEXT,
                align=align,
                shade=shade,
                valign=_VALIGN_TOP,
                para_after=2 if i == 3 else 0,
            )


_SUMMARY_HEADERS = ("偏移", "寄存器", "复位值", "说明")
_SUMMARY_WIDTHS = (Cm(2.8), Cm(4.0), Cm(3.5), Cm(7.7))
_SUMMARY_ALIGNS = (_ALIGN_C, _ALIGN_C, _ALIGN_C, _ALIGN_L)


def _add_summary(doc: Document, module: Module) -> None:
    regs = module.registers
    table = doc.add_table(rows=1 + len(regs), cols=4)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_fixed(table)
    _set_tr_flag(table.rows[0], "w:tblHeader")

    for i, (title, w) in enumerate(zip(_SUMMARY_HEADERS, _SUMMARY_WIDTHS)):
        table.rows[0].cells[i].width = w
        _write_cell(
            table.rows[0].cells[i], title, size_pt=_PT_TEXT, bold=True, shade=_SHADE_HDR
        )

    for row_i, reg in enumerate(regs, start=1):
        row = table.rows[row_i]
        _set_tr_flag(row, "w:cantSplit")
        reset = register_reset_value(reg, module.data_width)
        vals = (
            f"0x{reg.offset:04X}",
            reg.name,
            f"0x{reset:08X}",
            (reg.title or reg.description or "").strip(),
        )
        for i, (text, w, align) in enumerate(
            zip(vals, _SUMMARY_WIDTHS, _SUMMARY_ALIGNS)
        ):
            row.cells[i].width = w
            _write_cell(
                row.cells[i],
                text,
                size_pt=_PT_TEXT,
                align=align,
                valign=_VALIGN_TOP,
            )


def _heading(doc: Document, text: str, level: int = 1) -> None:
    p = doc.add_heading(text, level=level)
    _compact(p, before=10 if level >= 1 else 0, after=4)
    size = 16 if level == 0 else 12
    for run in p.runs:
        _set_run_font(run, size_pt=size, bold=True)


def _caption(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    _compact(p, before=8, after=2)
    _set_run_font(p.add_run(text), size_pt=_PT_TEXT, bold=True)


def _meta(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    _compact(p, before=0, after=2)
    _set_run_font(p.add_run(text), size_pt=_PT_TEXT)


def build_document(module: Module) -> Document:
    if module.data_width != 32:
        raise ValueError(
            f"docx backend requires data_width=32 (got {module.data_width})"
        )

    doc = Document()
    _set_document_font(doc)
    props = doc.core_properties
    props.author = AUTHOR
    props.last_modified_by = AUTHOR
    props.title = f"{module.name} 寄存器手册"
    props.subject = f"{PROJECT_NAME} generated register handbook"
    props.comments = f"{BANNER_LINE} | {LEGAL_LINE} | {DO_NOT_EDIT}"
    props.keywords = f"{PROJECT_NAME}, register handbook, {module.name}, {AUTHOR}"
    props.category = "Register Handbook"
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Cm(1.5)

    _heading(doc, f"{module.name} 寄存器手册", level=0)
    _meta(
        doc,
        f"总线：{module.bus.value.upper()}  |  数据位宽：{module.data_width}  |  "
        f"地址译码位宽：{module.addr_width}",
    )
    _meta(doc, HANDBOOK_ACCESS_NOTE)
    _meta(
        doc,
        f"{BANNER_LINE}  |  {LEGAL_LINE}",
    )

    _heading(doc, "寄存器一览", level=1)
    _add_summary(doc, module)

    for reg in module.registers:
        title = (reg.title or "").strip()
        _heading(doc, f"{reg.name} — {title}" if title else reg.name, level=1)
        reset = register_reset_value(reg, module.data_width)
        _meta(
            doc,
            f"地址 0x{reg.abs_addr:08X}  |  基址 0x{reg.base_addr:08X}  |  "
            f"偏移 0x{reg.offset:04X}  |  复位 0x{reset:08X}",
        )
        if reg.description:
            _meta(doc, reg.description.strip())

        _caption(doc, "位域缩略图")
        _add_bitmap(doc, reg)
        _caption(doc, "位域说明")
        _add_detail(doc, reg, module.data_width)

    return doc


def generate_docx(module: Module, path: str | Path) -> Path:
    out = Path(path)
    if out.suffix.lower() != ".docx":
        out = out / docx_filename(module)
    out.parent.mkdir(parents=True, exist_ok=True)
    build_document(module).save(str(out))
    return out
