"""Excel normalize: display styles only; cell values must not change."""

from __future__ import annotations

import zipfile
from pathlib import Path

from openpyxl import Workbook, load_workbook

from regtools.cli import main
from regtools.frontend.excel import EXCEL_HEADERS
from regtools.frontend.normalize import normalize_excel


def _run_cli(argv: list[str]) -> None:
    try:
        main(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        if code != 0:
            raise AssertionError(f"cli exited {code}: {argv}") from exc


def _snapshot(path: Path) -> list[list[object]]:
    wb = load_workbook(path)
    ws = wb["regs"]
    return [[c.value for c in row] for row in ws.iter_rows()]


def _write_sample(path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "regs"
    ws.append(list(EXCEL_HEADERS) + ["Note"])
    ws.append(
        [
            "cfgr",
            4005,
            18,
            "adc24_1",
            15,
            0,
            3,
            "RF_RW",
            0,
            "clk configuration",
            None,
            "low",
            "0：1分频\n1：2分频\n2：3分频",
            1,
            "keep extra",
        ]
    )
    wb.create_sheet("README")["A1"] = "keep me"
    wb.save(path)


def _fg(cell) -> str:
    rgb = cell.fill.fgColor.rgb
    return str(rgb)[-6:].upper()


def test_normalize_stripes_whole_register(tmp_path: Path) -> None:
    src = tmp_path / "src.xlsx"
    out = tmp_path / "out.xlsx"
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "regs"
    ws.append(list(EXCEL_HEADERS))
    for fname, msb in (("HI", 31), ("LO", 15)):
        ws.append(["CFGR3", "0", "18", fname, msb, msb, 1, "RF_RW", "0", None, None, None, None, 1])
    for fname, msb in (("A", 0),):
        ws.append(["CFGR4", "0", "1C", fname, msb, msb, 1, "RF_RW", "0", None, None, None, None, 1])
    wb.save(src)
    normalize_excel(src, out)
    ws2 = load_workbook(out)["regs"]
    blue, white = "E8F1FA", "FFFFFF"
    assert _fg(ws2.cell(2, 1)) == blue
    assert _fg(ws2.cell(3, 4)) == blue  # same register, not only first field
    assert _fg(ws2.cell(4, 1)) == white


def test_normalize_styles_only_preserves_values(tmp_path: Path) -> None:
    src = tmp_path / "src.xlsx"
    out = tmp_path / "out.xlsx"
    _write_sample(src)
    before = _snapshot(src)

    report = normalize_excel(src, out)
    assert report.rows >= 2
    after = _snapshot(out)
    assert after[1][0] == "CFGR"
    assert after[1][3] == "ADC24_1"
    assert after[1][9] == "CLK CONFIGURATION"
    assert after[1][11] == "low"
    assert after[1][12] == before[1][12]
    assert after[1][14] == "keep extra"
    assert after[1][2] == 18

    wb = load_workbook(out)
    assert wb["README"]["A1"].value == "keep me"
    ws = wb["regs"]
    assert ws.freeze_panes == "A2"
    assert ws.cell(1, 1).font.name == "微软雅黑"
    assert ws.cell(2, 1).font.name == "微软雅黑"
    assert ws.cell(2, 13).alignment.wrap_text is True
    assert (ws.row_dimensions[2].height or 0) > (ws.row_dimensions[1].height or 0)
    assert ws.cell(2, 15).value == "keep extra"
    assert ws.cell(2, 3).value == 18  # numeric cell left as-is
    assert report.uppercased >= 3


def test_normalize_dry_run_does_not_write(tmp_path: Path) -> None:
    src = tmp_path / "src.xlsx"
    _write_sample(src)
    before = src.read_bytes()
    dest = tmp_path / "should_not_exist.xlsx"
    normalize_excel(src, dest, dry_run=True)
    assert src.read_bytes() == before
    assert not dest.exists()


def test_normalize_cli(tmp_path: Path) -> None:
    src = tmp_path / "src.xlsx"
    out = tmp_path / "out.xlsx"
    _write_sample(src)
    _run_cli(["normalize", str(src), "-o", str(out)])
    assert out.is_file()
    _run_cli(["normalize", str(src), "--dry-run"])


def _regs_sheet_xml(path: Path) -> str:
    from regtools.frontend.normalize import _worksheet_zip_path

    with zipfile.ZipFile(path) as zf:
        return zf.read(_worksheet_zip_path(zf, "regs")).decode("utf-8")


def test_normalize_hides_number_stored_as_text(tmp_path: Path) -> None:
    src = tmp_path / "src.xlsx"
    out = tmp_path / "out.xlsx"
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "regs"
    ws.append(list(EXCEL_HEADERS))
    ws.append(["CTRL", "40050000", "0", "EN", 0, 0, 1, "RF_RW", "0", None, None, None, None, 1])
    ws.append(["STAT", "40050000", "1C", "BUSY", 0, 0, 1, "EXT_WT", "1", None, None, None, None, 1])
    wb.save(src)

    normalize_excel(src, out)
    xml = _regs_sheet_xml(out)
    assert xml.count("numberStoredAsText") == 1
    assert 'sqref="B:B C:C I:I"' in xml
    assert xml.count("<ignoredErrors>") == 1

    ws2 = load_workbook(out)["regs"]
    assert ws2.cell(2, 3).value == "0"
    assert ws2.cell(3, 3).value == "1C"
    assert ws2.cell(2, 3).number_format == "@"
    assert ws2.cell(3, 3).number_format == "@"

    normalize_excel(out, out)
    xml2 = _regs_sheet_xml(out)
    assert xml2.count("<ignoredErrors>") == 1
    assert xml2.count("numberStoredAsText") == 1
