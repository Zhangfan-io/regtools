"""Unit tests for Excel → IR frontend."""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import Workbook

from regtools.frontend.excel import load_excel, parse_addr
from regtools.models import BusType, HwAccess, SwAccess

HEADERS = [
    "RegsName",
    "BaseAddr",
    "OffsetAddr",
    "Fname",
    "Fstart",
    "Fend",
    "Fwidth",
    "AccessType",
    "Freset",
    "Fregtitle",
    "Fregdescription",
    "Ffunction",
    "Fdescription",
    "Open",
]


def _write_minimal_xlsx(path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "regs"
    ws.append(HEADERS)
    # CTRL @ 0x4005_0000 + 0x0 — fields MSB → LSB
    ws.append(
        [
            "CTRL",
            "40050000",
            "0",
            "MODE",
            7,
            4,
            4,
            "RF_WO",
            "5",
            "Control",
            "Main control register",
            "Mode",
            None,
            1,
        ]
    )
    ws.append(
        [
            "CTRL",
            "40050000",
            "0",
            "ENABLE",
            0,
            0,
            1,
            "RF_RW",
            "0",
            None,
            None,
            "Enable bit",
            "Software enable",
            1,
        ]
    )
    # STATUS @ same base, offset 0x4 — fabric-owned writethrough
    ws.append(
        [
            "STATUS",
            "40050000",
            "4",
            "BUSY",
            0,
            0,
            1,
            "EXT_WT",
            "0",
            "Status",
            None,
            "Busy flag",
            None,
            1,
        ]
    )
    # blank row should be skipped
    ws.append([None] * len(HEADERS))
    wb.save(path)


def test_parse_addr() -> None:
    assert parse_addr("40050000") == 0x40050000
    assert parse_addr("0x10") == 0x10
    # Excel numeric cells: digits are hex (legacy RegMake convention)
    assert parse_addr(208) == 0x208
    assert parse_addr(16) == 0x16
    assert parse_addr(None) is None
    assert parse_addr("") is None
    assert parse_addr("  ") is None


def test_load_excel_minimal(tmp_path: Path) -> None:
    xlsx = tmp_path / "demo_block.xlsx"
    _write_minimal_xlsx(xlsx)

    mod = load_excel(xlsx, bus=BusType.APB)
    assert mod.name == "demo_block"
    assert mod.bus is BusType.APB
    assert len(mod.registers) == 2

    ctrl, status = mod.registers
    assert ctrl.name == "CTRL"
    assert ctrl.base_addr == 0x40050000
    assert ctrl.offset == 0
    assert ctrl.title == "Control"
    assert ctrl.description == "Main control register"
    assert len(ctrl.fields) == 2

    mode, enable = ctrl.fields
    assert mode.name == "MODE"
    assert mode.msb == 7 and mode.lsb == 4 and mode.width == 4
    assert mode.sw_access is SwAccess.W
    assert mode.hw_access is HwAccess.R
    assert mode.reset == "5"
    assert mode.function == "Mode"

    assert enable.name == "ENABLE"
    assert enable.msb == 0 and enable.lsb == 0 and enable.width == 1
    assert enable.sw_access is SwAccess.WR
    assert enable.hw_access is HwAccess.R
    assert enable.reset == "0"
    assert enable.function == "Enable bit"

    from regtools.validate import ensure_valid

    ensure_valid(mod)

    assert status.name == "STATUS"
    assert status.offset == 4
    assert status.title == "Status"
    assert len(status.fields) == 1
    busy = status.fields[0]
    assert busy.name == "BUSY"
    assert busy.sw_access is SwAccess.WR
    assert busy.hw_access is HwAccess.WR


def test_load_excel_rejects_unknown_accesstype(tmp_path: Path) -> None:
    xlsx = tmp_path / "bad_access.xlsx"
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(HEADERS)
    ws.append(
        ["R0", "1000", "0", "A", 0, 0, 1, "CONFIG", "0", None, None, None, None, 1]
    )
    wb.save(xlsx)
    with pytest.raises(ValueError, match="unsupported AccessType"):
        load_excel(xlsx)


def test_load_excel_module_name_and_bus_str(tmp_path: Path) -> None:
    xlsx = tmp_path / "x.xlsx"
    _write_minimal_xlsx(xlsx)
    mod = load_excel(xlsx, module_name="sysreg", bus="ahb")
    assert mod.name == "sysreg"
    assert mod.bus is BusType.AHB


def test_load_excel_address_mismatch(tmp_path: Path) -> None:
    xlsx = tmp_path / "bad.xlsx"
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(HEADERS)
    ws.append(
        ["R0", "1000", "0", "B", 1, 1, 1, "RF_RW", "0", None, None, None, None, 1]
    )
    ws.append(
        ["R0", "1000", "4", "A", 0, 0, 1, "RF_RW", "0", None, None, None, None, 1]
    )
    wb.save(xlsx)
    with pytest.raises(ValueError, match="BaseAddr/OffsetAddr mismatch"):
        load_excel(xlsx)


def test_open_column_filters_fields(tmp_path: Path) -> None:
    """Open column present: only Open==1 rows become fields; 0/blank skipped."""
    xlsx = tmp_path / "open.xlsx"
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(HEADERS)
    ws.append(
        ["CTRL", "1000", "0", "ON", 1, 1, 1, "RF_RW", "0", None, None, None, None, 1]
    )
    ws.append(
        ["CTRL", "1000", "0", "OFF", 0, 0, 1, "RF_RW", "0", None, None, None, None, 0]
    )
    ws.append(
        ["STAT", "1000", "4", "SKIP", 0, 0, 1, "EXT_WT", "0", None, None, None, None, None]
    )
    wb.save(xlsx)
    mod = load_excel(xlsx, module_name="open")
    assert len(mod.registers) == 1
    assert mod.registers[0].name == "CTRL"
    assert [f.name for f in mod.registers[0].fields] == ["ON"]


def test_open_column_absent_includes_all(tmp_path: Path) -> None:
    """No Open column → backward compatible: all rows included."""
    xlsx = tmp_path / "no_open.xlsx"
    headers = [h for h in HEADERS if h != "Open"]
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(headers)
    ws.append(
        ["R0", "1000", "0", "A", 0, 0, 1, "RF_RW", "0", None, None, None, None]
    )
    wb.save(xlsx)
    mod = load_excel(xlsx, module_name="noopen")
    assert len(mod.registers) == 1
    assert mod.registers[0].fields[0].name == "A"


def test_numeric_addr_cell_warning(tmp_path: Path) -> None:
    """Ambiguous Excel numeric addresses warn; unambiguous 0/4 do not."""
    from regtools.validate import validate_report

    xlsx = tmp_path / "num_addr.xlsx"
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(HEADERS)
    # 208 as number → hex 0x208 ≠ decimal 208 → warning
    ws.append(
        ["R0", 208, 0, "A", 0, 0, 1, "RF_RW", "0", None, None, None, None, 1]
    )
    wb.save(xlsx)
    mod = load_excel(xlsx, module_name="num")
    assert mod.registers[0].base_addr == 0x208
    assert mod.registers[0].addr_from_numeric_cell is True
    report = validate_report(mod)
    assert report.ok
    assert any("numeric cell" in w for w in report.warnings)

    # Unambiguous numeric offset 4 (hex==dec) should not warn
    xlsx2 = tmp_path / "ok_addr.xlsx"
    wb2 = Workbook()
    ws2 = wb2.active
    assert ws2 is not None
    ws2.append(HEADERS)
    ws2.append(
        ["R1", "1000", 4, "B", 0, 0, 1, "RF_RW", "0", None, None, None, None, 1]
    )
    wb2.save(xlsx2)
    mod2 = load_excel(xlsx2, module_name="ok")
    assert mod2.registers[0].offset == 0x4
    assert mod2.registers[0].addr_from_numeric_cell is False
    assert validate_report(mod2).warnings == []


def test_optional_smoke_rcc_full() -> None:
    """Smoke: parse examples/rcc_full.xlsx if present."""
    root = Path(__file__).resolve().parents[1]
    path = root / "examples" / "rcc_full.xlsx"
    if not path.is_file():
        pytest.skip("examples/rcc_full.xlsx not found")
    mod = load_excel(path)
    assert mod.name
    assert len(mod.registers) >= 1
    assert all(len(r.fields) >= 1 for r in mod.registers)
