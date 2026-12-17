"""Tests for Word handbook (.docx) backend."""

from __future__ import annotations

from pathlib import Path

import pytest
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml.ns import qn
from openpyxl import Workbook

from regtools.backends.docx import build_document, docx_filename, generate_docx
from regtools.handbook import HANDBOOK_ACCESS, handbook_access
from regtools.load import load_module
from regtools.models import (
    AccessType,
    BusType,
    Field,
    HwAccess,
    Module,
    Register,
    SwAccess,
)


def _field(
    name: str,
    msb: int,
    lsb: int,
    *,
    sw: SwAccess = SwAccess.WR,
    hw: HwAccess = HwAccess.R,
    function: str | None = None,
    description: str | None = None,
) -> Field:
    return Field(
        name=name,
        msb=msb,
        lsb=lsb,
        width=msb - lsb + 1,
        sw_access=sw,
        hw_access=hw,
        reset="0",
        function=function,
        description=description,
    )


def _demo_module() -> Module:
    return Module(
        name="demo",
        bus=BusType.APB,
        data_width=32,
        addr_width=12,
        registers=[
            Register(
                name="SECCFGR",
                base_addr=0x40020000,
                offset=0,
                title="Security configuration",
                fields=[
                    _field(
                        "CDC2SEC",
                        12,
                        12,
                        function="CDC2安全访问模式",
                        description="0：secure\n1：nonsecure",
                    ),
                    _field(
                        "BUSY",
                        1,
                        1,
                        sw=SwAccess.R,
                        hw=HwAccess.WR,
                        function="Busy",
                    ),
                    _field("RTSEC", 0, 0, function="RTC安全访问模式"),
                ],
            )
        ],
    )


def test_handbook_access_map_covers_all_seven() -> None:
    assert set(HANDBOOK_ACCESS) == set(AccessType)
    assert HANDBOOK_ACCESS[AccessType.RF_RW] == "R/W"
    assert HANDBOOK_ACCESS[AccessType.EXT_WT] == "R/W*"
    assert HANDBOOK_ACCESS[AccessType.EXT_STATUS] == "R"
    assert HANDBOOK_ACCESS[AccessType.RF_W1C] == "W1C"
    assert HANDBOOK_ACCESS[AccessType.RF_STICKY] == "W1C"
    assert HANDBOOK_ACCESS[AccessType.RF_WO] == "W"
    assert HANDBOOK_ACCESS[AccessType.RF_PULSE] == "W"


def _run_fonts(run) -> dict[str, str]:
    rPr = run._element.find(qn("w:rPr"))
    if rPr is None:
        return {}
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        return {}
    return {
        "ascii": rFonts.get(qn("w:ascii")),
        "hAnsi": rFonts.get(qn("w:hAnsi")),
        "eastAsia": rFonts.get(qn("w:eastAsia")),
        "cs": rFonts.get(qn("w:cs")),
    }


def _first_styled_run(doc) -> object:
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    for run in p.runs:
                        fonts = _run_fonts(run)
                        if fonts:
                            return run
    raise AssertionError("no styled run in tables")


def test_docx_filename() -> None:
    assert docx_filename(_demo_module()) == "demo_regs.docx"


def test_docx_uses_microsoft_yahei() -> None:
    doc = build_document(_demo_module())
    expected = {
        "ascii": "微软雅黑",
        "hAnsi": "微软雅黑",
        "eastAsia": "微软雅黑",
        "cs": "微软雅黑",
    }
    heading = doc.paragraphs[0].runs[0]
    assert _run_fonts(heading) == expected
    assert _run_fonts(_first_styled_run(doc)) == expected


def test_build_document_structure() -> None:
    doc = build_document(_demo_module())
    assert len(doc.tables) == 3

    bitmap = doc.tables[1]
    assert len(bitmap.rows) == 4
    assert len(bitmap.columns) == 16

    detail = doc.tables[2]
    assert [c.text.strip() for c in detail.rows[0].cells] == [
        "位域",
        "标记",
        "功能",
        "说明",
        "读写",
    ]

    by_mark = {r.cells[1].text.strip(): r for r in detail.rows[1:]}
    assert by_mark["Reserved"].cells[4].text.strip() == "R"
    assert by_mark["CDC2SEC"].cells[4].text.strip() == "R/W"
    assert by_mark["BUSY"].cells[4].text.strip() == "R"
    assert by_mark["RTSEC"].cells[4].text.strip() == "R/W"

    desc = by_mark["CDC2SEC"].cells[3]
    assert [p.text for p in desc.paragraphs] == ["0：secure", "1：nonsecure"]
    assert desc.vertical_alignment == WD_CELL_VERTICAL_ALIGNMENT.TOP
    assert (
        detail.rows[0].cells[3].vertical_alignment == WD_CELL_VERTICAL_ALIGNMENT.CENTER
    )
    assert detail.rows[0]._tr.trPr.find(qn("w:tblHeader")) is not None
    assert by_mark["CDC2SEC"]._tr.trPr.find(qn("w:cantSplit")) is not None


def test_access_kinds_handbook_labels() -> None:
    root = Path(__file__).resolve().parents[1]
    module = load_module(root / "examples" / "access_kinds.ir.json")
    doc = build_document(module)
    expected = {handbook_access(f) for _, f in module.all_fields()} | {"R"}

    for table in doc.tables:
        hdr = [c.text.strip() for c in table.rows[0].cells]
        if hdr[:5] != ["位域", "标记", "功能", "说明", "读写"]:
            continue
        for row in table.rows[1:]:
            assert row.cells[4].text.strip() in expected


def test_generate_docx_writes_file(tmp_path: Path) -> None:
    out = generate_docx(_demo_module(), tmp_path)
    assert out.is_file() and out.stat().st_size > 1000


def test_example_gtzc_seccfgr_docx(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    module = load_module(root / "examples" / "gtzc_seccfgr.ir.json")
    assert generate_docx(module, tmp_path).is_file()

    doc = build_document(module)
    bitmap = doc.tables[1]
    assert all(c.text.strip() == "Res." for c in bitmap.rows[1].cells)
    assert "CDC2SEC" in bitmap.rows[3].cells[3].text

    first = doc.tables[2].rows[1]
    assert first.cells[0].text.strip() == "Bit31:13"
    assert first.cells[4].text.strip() == "R"

    cdc = next(
        r for r in doc.tables[2].rows[1:] if r.cells[1].text.strip() == "CDC2SEC"
    )
    assert cdc.cells[4].text.strip() == "R/W"
    assert [p.text for p in cdc.cells[3].paragraphs] == ["0：secure", "1：nonsecure"]


def test_excel_fdescription_newlines_reach_docx(tmp_path: Path) -> None:
    """Excel Alt+Enter in Fdescription is IR \\n and Word 说明 paragraphs."""
    from regtools.frontend.excel import load_excel

    xlsx = tmp_path / "desc.xlsx"
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "regs"
    ws.append(
        [
            "RegsName",
            "BaseAddr",
            "OffsetAddr",
            "Fname",
            "Fstart",
            "Fend",
            "Fwidth",
            "AccessType",
            "Freset",
            "Ffunction",
            "Fdescription",
        ]
    )
    ws.append(
        [
            "CTRL",
            "40050000",
            "0",
            "MODE",
            1,
            0,
            2,
            "RF_RW",
            "0",
            "Operating mode",
            "0：Idle\n1：Run\n\n2：Sleep",
        ]
    )
    wb.save(xlsx)

    mod = load_excel(xlsx, bus=BusType.APB, module_name="desc")
    assert mod.registers[0].fields[0].description == "0：Idle\n1：Run\n\n2：Sleep"

    doc = build_document(mod)
    detail = doc.tables[2]
    mode = next(r for r in detail.rows[1:] if r.cells[1].text.strip() == "MODE")
    assert mode.cells[2].text.strip() == "Operating mode"
    assert [p.text for p in mode.cells[3].paragraphs] == [
        "0：Idle",
        "1：Run",
        "2：Sleep",
    ]
    assert mode.cells[3].vertical_alignment == WD_CELL_VERTICAL_ALIGNMENT.TOP


def test_cli_emit_docx(tmp_path: Path) -> None:
    from regtools.cli import main

    root = Path(__file__).resolve().parents[1]
    ir = root / "examples" / "gtzc_seccfgr.ir.json"
    out_dir = tmp_path / "out"
    with pytest.raises(SystemExit) as exc:
        main(["generate", str(ir), "--out", str(out_dir), "--emit", "docx"])
    assert exc.value.code == 0
    assert (out_dir / "gtzc_seccfgr" / "gtzc_seccfgr_regs.docx").is_file()
