"""Excel display styles, plus uppercase on RegsName / Fname / Fregtitle."""

from __future__ import annotations

import math
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

_FONT = "微软雅黑"
_SIZE = 11
_HEADER_FILL = "1F4E79"
_HEADER_FONT_COLOR = "FFFFFF"
_REG_FILL_A = "E8F1FA"
_REG_FILL_B = "FFFFFF"
_ROW_PT = 20
_HEADER_PT = 22
_LINE_PT = 16
_ROW_MAX_PT = 140

_COL_WIDTHS = {
    "RegsName": 16,
    "BaseAddr": 14,
    "OffsetAddr": 12,
    "Count": 8,
    "Stride": 8,
    "Fname": 18,
    "Fstart": 9,
    "Fend": 9,
    "Fwidth": 9,
    "AccessType": 14,
    "Freset": 10,
    "Fregtitle": 28,
    "Fregdescription": 32,
    "Ffunction": 22,
    "Fdescription": 48,
    "Open": 8,
}
_WRAP_HEADERS = frozenset({"Fdescription", "Fregdescription"})
_CENTER_HEADERS = frozenset(
    {"Count", "Stride", "Fstart", "Fend", "Fwidth", "AccessType", "Freset", "Open"}
)
_UPPER_HEADERS = frozenset({"RegsName", "Fname", "Fregtitle"})
# Hex digit-strings must stay text (`1C`, `0`) so Excel does not coerce them.
# Keep them as text, but tell Excel not to flag "number stored as text".
_TEXT_HEX_HEADERS = frozenset({"BaseAddr", "OffsetAddr", "Freset"})

_SS_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_IGNORED_ERRORS_RE = re.compile(rb"<ignoredErrors\b[^>]*>.*?</ignoredErrors>", re.DOTALL)
_WORKSHEET_CLOSE_RE = re.compile(rb"</worksheet>")


@dataclass
class NormalizeReport:
    path: str
    rows: int = 0
    cols: int = 0
    uppercased: int = 0

    def summary_lines(self) -> list[str]:
        return [
            f"styled {self.rows} rows × {self.cols} cols",
            f"RegsName/Fname/Fregtitle uppercased: {self.uppercased}",
        ]


def _regs_sheet(wb) -> Worksheet:
    if "regs" in wb.sheetnames:
        return wb["regs"]
    ws = wb.active
    if ws is None:
        raise ValueError("Workbook has no usable sheet")
    return ws


def _header_key(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _visual_lines(value: object, col_width: float) -> int:
    """Count display lines: existing ``\\n`` plus wrap by column width. Does not edit text."""
    if not isinstance(value, str) or not value:
        return 1
    usable = max(float(col_width), 8.0)
    total = 0
    for para in value.split("\n"):
        units = 0.0
        for ch in para:
            units += 1.7 if ord(ch) > 0x2E80 else 1.05
        total += max(1, math.ceil(units / usable) if para else 1)
    return total


def _style_sheet(ws: Worksheet) -> NormalizeReport:
    header_font = Font(name=_FONT, size=_SIZE, bold=True, color=_HEADER_FONT_COLOR)
    body_font = Font(name=_FONT, size=_SIZE)
    header_fill = PatternFill("solid", fgColor=_HEADER_FILL)
    stripe_fills = (
        PatternFill("solid", fgColor=_REG_FILL_A),
        PatternFill("solid", fgColor=_REG_FILL_B),
    )
    thin = Side(style="thin", color="B4C4D4")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap_top = Alignment(wrap_text=True, vertical="top")
    top = Alignment(vertical="center")
    center = Alignment(horizontal="center", vertical="center")

    max_row = ws.max_row or 1
    max_col = ws.max_column or 1
    headers = [_header_key(ws.cell(1, c).value) for c in range(1, max_col + 1)]
    wrap_cols = {i + 1 for i, name in enumerate(headers) if name in _WRAP_HEADERS}
    center_cols = {i + 1 for i, name in enumerate(headers) if name in _CENTER_HEADERS}
    upper_cols = {i + 1 for i, name in enumerate(headers) if name in _UPPER_HEADERS}
    hex_cols = {i + 1 for i, name in enumerate(headers) if name in _TEXT_HEX_HEADERS}
    name_col = headers.index("RegsName") + 1 if "RegsName" in headers else None
    col_widths = [
        _COL_WIDTHS.get(headers[c - 1], 14) for c in range(1, max_col + 1)
    ]

    for col in range(1, max_col + 1):
        ws.column_dimensions[get_column_letter(col)].width = col_widths[col - 1]
        cell = ws.cell(1, col)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    ws.row_dimensions[1].height = _HEADER_PT
    prev_reg: object = object()
    stripe = 0
    started = False
    uppercased = 0
    for row in range(2, max_row + 1):
        for col in upper_cols:
            cell = ws.cell(row, col)
            if isinstance(cell.value, str):
                raised = cell.value.upper()
                if raised != cell.value:
                    cell.value = raised
                    uppercased += 1
        lines = 1
        if name_col is not None:
            reg = ws.cell(row, name_col).value
            if started and reg != prev_reg:
                stripe += 1
            started = True
            prev_reg = reg
        row_fill = stripe_fills[stripe % 2]
        for col in range(1, max_col + 1):
            cell = ws.cell(row, col)
            cell.font = body_font
            cell.border = border
            cell.fill = row_fill
            if col in wrap_cols:
                cell.alignment = wrap_top
                lines = max(lines, _visual_lines(cell.value, col_widths[col - 1]))
            elif col in center_cols:
                cell.alignment = center
            else:
                cell.alignment = top
            if col in hex_cols and isinstance(cell.value, str):
                cell.number_format = "@"
        ws.row_dimensions[row].height = min(
            _ROW_PT + _LINE_PT * (lines - 1), _ROW_MAX_PT
        )

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(max_col)}{max_row}"
    ws.sheet_view.showGridLines = False
    report = NormalizeReport(path="", rows=max_row, cols=max_col, uppercased=uppercased)
    return report


def _hex_text_columns(headers: Sequence[str]) -> list[int]:
    return [i + 1 for i, name in enumerate(headers) if name in _TEXT_HEX_HEADERS]


def _worksheet_zip_path(zf: zipfile.ZipFile, sheet_title: str) -> str:
    wb = ET.fromstring(zf.read("xl/workbook.xml"))
    rid = None
    for sheet in wb.findall(f"{{{_SS_NS}}}sheets/{{{_SS_NS}}}sheet"):
        if sheet.get("name") == sheet_title:
            rid = sheet.get(f"{{{_REL_NS}}}id")
            break
    if not rid:
        raise ValueError(f"sheet {sheet_title!r} not found in workbook")
    rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    for rel in rels.findall(f"{{{_PKG_REL_NS}}}Relationship"):
        if rel.get("Id") != rid:
            continue
        target = (rel.get("Target") or "").replace("\\", "/")
        if target.startswith("/"):
            return target.lstrip("/")
        return "xl/" + target.lstrip("./")
    raise ValueError(f"relationship {rid!r} for sheet {sheet_title!r} not found")


def suppress_number_stored_as_text(
    path: str | Path,
    *,
    sheet_title: str = "regs",
    headers: Sequence[str] | None = None,
) -> None:
    """Hide Excel's 'number stored as text' flag on hex address/reset columns.

    Values stay text (needed for ``1C``-style hex). openpyxl cannot emit
    ``ignoredErrors``, so this patches the worksheet XML after save.
    """
    xlsx = Path(path)
    if headers is None:
        wb = load_workbook(xlsx, read_only=True, data_only=False)
        try:
            ws = wb[sheet_title] if sheet_title in wb.sheetnames else wb.active
            if ws is None:
                return
            sheet_title = ws.title
            headers = [
                h.strip() if isinstance(h, str) else ""
                for h in next(ws.iter_rows(min_row=1, max_row=1, values_only=True))
            ]
        finally:
            wb.close()
    cols = _hex_text_columns(headers)
    if not cols:
        return
    sqref = " ".join(f"{get_column_letter(c)}:{get_column_letter(c)}" for c in cols)
    snippet = (
        "<ignoredErrors>"
        f'<ignoredError sqref="{sqref}" numberStoredAsText="1"/>'
        "</ignoredErrors>"
    ).encode("ascii")

    tmp = xlsx.with_name(xlsx.name + ".tmp")
    try:
        with zipfile.ZipFile(xlsx, "r") as zin:
            part = _worksheet_zip_path(zin, sheet_title)
            xml = _IGNORED_ERRORS_RE.sub(b"", zin.read(part))
            xml, n = _WORKSHEET_CLOSE_RE.subn(snippet + rb"</worksheet>", xml, count=1)
            if n != 1:
                raise ValueError(f"cannot insert ignoredErrors into {part}")
            with zipfile.ZipFile(tmp, "w") as zout:
                for info in zin.infolist():
                    data = xml if info.filename == part else zin.read(info.filename)
                    if info.filename == part:
                        zout.writestr(
                            info.filename, data, compress_type=info.compress_type
                        )
                    else:
                        zout.writestr(info, data)
        tmp.replace(xlsx)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def normalize_excel(
    src: str | Path,
    dest: str | Path | None = None,
    *,
    dry_run: bool = False,
) -> NormalizeReport:
    """Style ``src`` and save to ``dest`` (default: overwrite ``src``).

    Display only, except ``RegsName`` / ``Fname`` / ``Fregtitle`` are forced uppercase.
    """
    src_path = Path(src)
    dest_path = Path(dest) if dest is not None else src_path
    wb = load_workbook(src_path)
    if "regs" not in wb.sheetnames and "readme" in wb.sheetnames:
        raise ValueError(
            "normalize does not support multi-block workbooks "
            "(readme + block sheets) yet"
        )
    ws = _regs_sheet(wb)
    report = _style_sheet(ws)
    report.path = str(src_path)
    if not dry_run:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        wb.save(dest_path)
        headers = [_header_key(ws.cell(1, c).value) for c in range(1, (ws.max_column or 1) + 1)]
        suppress_number_stored_as_text(
            dest_path, sheet_title=ws.title, headers=headers
        )
    return report
