"""Tests for multi-block Excel workbooks (readme + one regs sheet per block)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from regtools.cli import main
from regtools.frontend.excel import load_excel
from regtools.frontend.multiblock import (
    is_multiblock_workbook,
    load_multiblock_workbook,
    normalize_block_name,
)
from regtools.load import load_input, load_module, load_modules
from regtools.models import AccessType
from regtools.validate import validate_report

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "soc_multiblock.xlsx"

HDR_NO_BASE = [
    "RegsName",
    "OffsetAddr",
    "Fname",
    "Fstart",
    "Fend",
    "Fwidth",
    "AccessType",
    "Freset",
]
HDR_WITH_BASE = [
    "RegsName",
    "BaseAddr",
    "OffsetAddr",
    "Fname",
    "Fstart",
    "Fend",
    "Fwidth",
    "AccessType",
    "Freset",
]


def _run_cli(argv: list[str]) -> int:
    try:
        main(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    return 0


def _block_row(
    reg: str = "R0",
    off: str = "0",
    fname: str = "F",
    msb: int = 0,
    lsb: int = 0,
    width: int = 1,
    access: str = "RF_RW",
    reset: str = "0",
    base: str | None = None,
    *,
    with_base: bool = False,
) -> list[object]:
    row: list[object] = [reg]
    if with_base:
        row.append(base)
    row.extend([off, fname, msb, lsb, width, access, reset])
    return row


def _write_book(
    path: Path,
    readme_rows: list[list[object]],
    sheets: dict[str, tuple[list[str], list[list[object]]]],
    *,
    readme_headers: list[str] | None = None,
) -> Path:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "readme"
    ws.append(readme_headers or ["BLOCK", "OFFSET", "RANGE"])
    for row in readme_rows:
        ws.append(row)
    for name, (headers, rows) in sheets.items():
        sh = wb.create_sheet(name)
        sh.append(headers)
        for row in rows:
            sh.append(row)
    wb.save(path)
    return path


def test_normalize_block_name() -> None:
    assert normalize_block_name(" sys_cfg ") == "sys_cfg"
    assert normalize_block_name("sys-cfg 1") == "sys_cfg_1"
    assert normalize_block_name("1st block") == "_1st_block"
    assert normalize_block_name("SYS.CFG") == "SYS_CFG"


def test_example_multiblock_workbook_loads_three_blocks() -> None:
    assert EXAMPLE.is_file()
    assert is_multiblock_workbook(EXAMPLE)
    loaded = load_input(EXAMPLE)
    assert loaded.multi_block is True
    assert loaded.errors == []
    assert [m.name for m in loaded.modules] == ["sys_cfg", "sys_status", "sys_irq"]
    assert [(b.name, b.offset, b.range) for b in loaded.blocks] == [
        ("sys_cfg", 0x40050000, 0x100),
        ("sys_status", 0x40050400, 0x40),
        ("sys_irq", 0x40050500, 0x40),
    ]
    # Address gaps between blocks (no overlap): cfg ends at 0x400500FF,
    # status starts at 0x40050400, irq starts at 0x40050500.
    assert 0x40050000 + 0x100 <= 0x40050400
    assert 0x40050400 + 0x40 <= 0x40050500

    expected = {
        "sys_cfg": [
            ("CTRL", 0x40050000, 0),
            ("CFG", 0x40050004, 4),
            ("CMD", 0x40050008, 8),
        ],
        "sys_status": [
            ("STATUS", 0x40050400, 0),
            ("WT", 0x40050404, 4),
        ],
        "sys_irq": [("IRQ", 0x40050500, 0)],
    }
    for module in loaded.modules:
        report = validate_report(module)
        assert report.ok, report.errors
        assert report.warnings == []
        assert [
            (r.name, r.abs_addr, r.offset) for r in module.registers
        ] == expected[module.name]

    access_types = {
        f.access_type
        for m in loaded.modules
        for r in m.registers
        for f in r.fields
    }
    assert access_types == set(AccessType)
    assert sum(len(m.registers) for m in loaded.modules) == 6
    assert sum(
        len(r.fields) for m in loaded.modules for r in m.registers
    ) == 10
    # BaseAddr column is optional: sys_cfg omits it, sys_status fills it.
    assert loaded.blocks[1].module is not None
    assert loaded.blocks[1].module.registers[0].base_addr == 0x40050400


def test_multiblock_blocks_equal_single_table_modules(tmp_path: Path) -> None:
    """Each block sheet produces the same Module IR as a single-table workbook."""
    multi = load_multiblock_workbook(EXAMPLE)
    assert multi.errors == []
    src_wb = load_workbook(EXAMPLE, data_only=True)
    for entry in multi.entries:
        assert entry.module is not None
        src_ws = src_wb[entry.name]
        rows = list(src_ws.iter_rows(values_only=True))
        headers = list(rows[0])
        had_base = "BaseAddr" in headers
        if not had_base:
            headers.insert(1, "BaseAddr")
        wb = Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = "regs"
        ws.append(headers)
        for row in rows[1:]:
            if not any(v is not None and str(v).strip() for v in row):
                continue
            values = list(row)
            if not had_base:
                values.insert(1, f"{entry.offset:X}")
            ws.append(values)
        single_path = tmp_path / f"{entry.module_name}_single.xlsx"
        wb.save(single_path)
        single = load_excel(single_path, module_name=entry.module_name)
        assert single.to_dict() == entry.module.to_dict()


def test_single_table_format_with_readme_notes_stays_single(tmp_path: Path) -> None:
    """A legacy single-table workbook with a README notes sheet is not multi-block."""
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "regs"
    ws.append(HDR_WITH_BASE)
    ws.append(_block_row("CTRL", "0", "EN", access="RF_RW", base="40050000", with_base=True))
    notes = wb.create_sheet("README")
    notes["A1"] = "notes only (not the readme block table)"
    path = tmp_path / "legacy.xlsx"
    wb.save(path)

    assert not is_multiblock_workbook(path)
    loaded = load_input(path, module_name="legacy")
    assert loaded.multi_block is False
    assert loaded.errors == []
    assert [m.name for m in loaded.modules] == ["legacy"]
    mod = load_module(path, module_name="legacy")
    assert mod.registers[0].base_addr == 0x40050000
    assert load_modules(path, module_name="legacy") == [mod]


def test_multiblock_base_addr_optional_blank_and_mismatch(tmp_path: Path) -> None:
    # Blank BaseAddr falls back to readme OFFSET.
    path = _write_book(
        tmp_path / "blank_base.xlsx",
        [["BLK", "1000", "100"]],
        {
            "BLK": (
                HDR_WITH_BASE,
                [
                    _block_row(
                        "R0", "4", "F", access="RF_RW", base=None, with_base=True
                    )
                ],
            )
        },
    )
    res = load_multiblock_workbook(path)
    assert res.errors == []
    assert res.modules[0].registers[0].base_addr == 0x1000
    assert res.modules[0].registers[0].abs_addr == 0x1004

    # BaseAddr provided but different from readme OFFSET -> sheet + row error.
    bad = _write_book(
        tmp_path / "mismatch.xlsx",
        [["BLK", "1000", "100"]],
        {
            "BLK": (
                HDR_WITH_BASE,
                [
                    _block_row(
                        "R0", "4", "F", access="RF_RW", base="2000", with_base=True
                    )
                ],
            )
        },
    )
    res_bad = load_multiblock_workbook(bad)
    assert res_bad.modules == []
    assert any(
        "Sheet 'BLK' row 2" in e
        and "does not match readme OFFSET 0x1000" in e
        for e in res_bad.errors
    )


def test_multiblock_overlap_duplicate_missing_sheet_and_range_errors(
    tmp_path: Path,
) -> None:
    # Overlapping block address ranges.
    overlap = _write_book(
        tmp_path / "overlap.xlsx",
        [["A", "1000", "100"], ["B", "1080", "100"]],
        {
            "A": (HDR_NO_BASE, [_block_row("R0", "0")]),
            "B": (HDR_NO_BASE, [_block_row("R1", "0")]),
        },
    )
    res = load_multiblock_workbook(overlap)
    assert any(
        "Sheet 'readme' row 3" in e
        and "overlaps block 'A'" in e
        and "Sheet 'readme' row 2" in e
        for e in res.errors
    )
    assert _run_cli(["validate", str(overlap)]) == 1

    # Duplicate BLOCK rows (and case-insensitive duplicates).
    dup = _write_book(
        tmp_path / "dup.xlsx",
        [["A", "1000", "100"], ["A", "2000", "100"]],
        {"A": (HDR_NO_BASE, [_block_row("R0", "0")])},
    )
    res_dup = load_multiblock_workbook(dup)
    assert any(
        "Sheet 'readme' row 3" in e and "duplicate BLOCK 'A'" in e
        for e in res_dup.errors
    )

    # Duplicate after normalization (sys-cfg vs sys_cfg) also rejected.
    dup_norm = _write_book(
        tmp_path / "dup_norm.xlsx",
        [["sys-cfg", "1000", "100"], ["sys_cfg", "2000", "100"]],
        {
            "sys-cfg": (HDR_NO_BASE, [_block_row("R0", "0")]),
            "sys_cfg": (HDR_NO_BASE, [_block_row("R1", "0")]),
        },
    )
    res_dup_norm = load_multiblock_workbook(dup_norm)
    assert any(
        "Sheet 'readme' row 3" in e and "duplicate module name" in e
        for e in res_dup_norm.errors
    )

    # Missing block worksheet.
    missing = _write_book(
        tmp_path / "missing.xlsx",
        [["A", "1000", "100"], ["B", "2000", "100"]],
        {"A": (HDR_NO_BASE, [_block_row("R0", "0")])},
    )
    res_missing = load_multiblock_workbook(missing)
    assert any(
        "Sheet 'readme' row 3" in e
        and "worksheet 'B' not found" in e
        for e in res_missing.errors
    )

    # Register offset/word outside [0, RANGE): OFFSET+RANGE = 0x1000..0x100F.
    out_of_range = _write_book(
        tmp_path / "range.xlsx",
        [["A", "1000", "10"]],
        {
            "A": (
                HDR_NO_BASE,
                [_block_row("R0", "E", "F")],  # 0xE + 4-byte word > 0x10
            )
        },
    )
    res_range = load_multiblock_workbook(out_of_range)
    assert any(
        "Sheet 'A' row 2" in e and "outside block RANGE 0x10" in e
        for e in res_range.errors
    )

    # Exact end offset (0x10) is also outside [0, RANGE).
    at_end = _write_book(
        tmp_path / "at_end.xlsx",
        [["A", "1000", "10"]],
        {"A": (HDR_NO_BASE, [_block_row("R0", "10", "F")])},
    )
    res_end = load_multiblock_workbook(at_end)
    assert any(
        "Sheet 'A' row 2" in e and "outside block RANGE 0x10" in e
        for e in res_end.errors
    )


def test_multiblock_readme_header_and_empty_sheet_errors(tmp_path: Path) -> None:
    bad_readme = _write_book(
        tmp_path / "bad_readme.xlsx",
        [["A", "1000"]],
        {"A": (HDR_NO_BASE, [_block_row("R0", "0")])},
        readme_headers=["BLOCK", "OFFSET"],
    )
    res = load_multiblock_workbook(bad_readme)
    assert any(
        "Sheet 'readme' row 1" in e and "RANGE" in e for e in res.errors
    )

    empty_sheet = _write_book(
        tmp_path / "empty_sheet.xlsx",
        [["A", "1000", "100"]],
        {"A": (HDR_NO_BASE, [])},
    )
    res_empty = load_multiblock_workbook(empty_sheet)
    assert any(
        "Sheet 'A' row 1" in e and "no register rows" in e
        for e in res_empty.errors
    )


def test_multiblock_loader_rejects_name_override_and_parse_errors(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="--name is not supported for multi-block"):
        load_input(EXAMPLE, module_name="override")
    with pytest.raises(ValueError, match="multi-block"):
        load_module(EXAMPLE)

    bad_access = _write_book(
        tmp_path / "bad_access.xlsx",
        [["BLK", "1000", "100"]],
        {"BLK": (HDR_NO_BASE, [_block_row("R0", "0", access="CONFIG")])},
    )
    res = load_multiblock_workbook(bad_access)
    assert any(
        "Sheet 'BLK' row 2" in e and "unsupported AccessType" in e
        for e in res.errors
    )


def test_multiblock_validate_errors_are_prefixed_with_sheet(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Two overlapping fields in a block: loader succeeds, validate_report errors.
    overlap_fields = _write_book(
        tmp_path / "overlap_fields.xlsx",
        [["BLK", "1000", "100"]],
        {
            "BLK": (
                HDR_NO_BASE,
                [
                    _block_row("R0", "0", "A", msb=0, lsb=0),
                    _block_row("R0", "0", "B", msb=0, lsb=0),
                ],
            )
        },
    )
    code = _run_cli(["validate", str(overlap_fields)])
    captured = capsys.readouterr()
    assert code == 1
    assert "Sheet 'BLK':" in captured.err
    assert "bit overlap" in captured.err


def test_multiblock_validate_cli_text_and_json(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert _run_cli(["validate", str(EXAMPLE)]) == 0
    out = capsys.readouterr()
    assert "OK: sys_cfg (3 registers, 5 fields" in out.out
    assert "OK: sys_status (2 registers, 3 fields" in out.out
    assert "OK: sys_irq (1 registers, 2 fields" in out.out
    assert (
        "OK: soc_multiblock (3 blocks, 6 registers, 10 fields, "
        "bus=apb, addr_width=12, warnings=0)"
    ) in out.out
    assert out.err == ""

    assert _run_cli(["validate", str(EXAMPLE), "--format", "json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] is True
    result = doc["results"][0]
    assert result["multi_block"] is True
    assert result["workbook"] == "soc_multiblock"
    assert result["blocks_count"] == 3
    assert result["registers"] == 6
    assert result["fields"] == 10
    assert [b["module"] for b in result["blocks"]] == [
        "sys_cfg",
        "sys_status",
        "sys_irq",
    ]
    assert result["blocks"][0]["base_addr"] == 0x40050000
    assert result["blocks"][0]["range"] == 0x100


def test_multiblock_generate_cli_layout_emit_and_flags(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    assert _run_cli(["generate", str(EXAMPLE), "--out", str(out)]) == 0
    capsys.readouterr()
    for block in ("sys_cfg", "sys_status", "sys_irq"):
        block_dir = out / "soc_multiblock" / block
        assert block_dir.is_dir()
        files = sorted(p.name for p in block_dir.iterdir())
        assert files == [
            f"{block}_ahb_rf.v",
            f"{block}_apb_rf.v",
            f"{block}_ral_pkg.sv",
            f"{block}_regs.h",
            f"{block}_rf.vh",
        ]
    # Cross-check block base addresses in generated C headers.
    assert "SYS_CFG_BASE_ADDR  0x40050000u" in (
        out / "soc_multiblock" / "sys_cfg" / "sys_cfg_regs.h"
    ).read_text(encoding="utf-8")
    assert "SYS_STATUS_BASE_ADDR  0x40050400u" in (
        out / "soc_multiblock" / "sys_status" / "sys_status_regs.h"
    ).read_text(encoding="utf-8")
    assert "SYS_IRQ_BASE_ADDR  0x40050500u" in (
        out / "soc_multiblock" / "sys_irq" / "sys_irq_regs.h"
    ).read_text(encoding="utf-8")

    # --emit / --bus / --addr-width apply to every block.
    out2 = tmp_path / "out2"
    assert (
        _run_cli(
            [
                "generate",
                str(EXAMPLE),
                "--out",
                str(out2),
                "--emit",
                "rtl",
                "--bus",
                "ahb",
                "--addr-width",
                "8",
            ]
        )
        == 0
    )
    capsys.readouterr()
    for block in ("sys_cfg", "sys_status", "sys_irq"):
        files = sorted(
            p.name for p in (out2 / "soc_multiblock" / block).iterdir()
        )
        assert files == [f"{block}_ahb_rf.v"]
        text = (out2 / "soc_multiblock" / block / f"{block}_ahb_rf.v").read_text(
            encoding="utf-8"
        )
        assert "parameter AW = 7" in text

    # --name is rejected explicitly for multi-block workbooks.
    assert (
        _run_cli(
            [
                "generate",
                str(EXAMPLE),
                "--out",
                str(tmp_path / "bad"),
                "--name",
                "override",
            ]
        )
        == 1
    )
    err = capsys.readouterr().err
    assert "--name is not supported for multi-block" in err


def test_multiblock_check_and_dump_ir_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    golden_root = tmp_path / "golden_out"
    assert (
        _run_cli(
            [
                "generate",
                str(EXAMPLE),
                "--out",
                str(golden_root),
                "--emit",
                "c-header,ral",
            ]
        )
        == 0
    )
    capsys.readouterr()
    golden = golden_root / "soc_multiblock"
    assert _run_cli(
        [
            "check",
            str(EXAMPLE),
            "--golden",
            str(golden),
            "--emit",
            "c-header,ral",
        ]
    ) == 0
    out = capsys.readouterr().out
    assert "OK: sys_cfg/sys_cfg_regs.h matches golden" in out
    assert "OK: sys_irq/sys_irq_ral_pkg.sv matches golden" in out

    # Missing golden for one block fails and names the block path.
    (golden / "sys_status" / "sys_status_regs.h").unlink()
    assert _run_cli(
        [
            "check",
            str(EXAMPLE),
            "--golden",
            str(golden),
            "--emit",
            "c-header,ral",
        ]
    ) == 1
    err = capsys.readouterr().err
    assert "missing golden" in err
    assert "sys_status" in err

    # dump-ir writes a JSON array of per-block Module dicts.
    ir_out = tmp_path / "soc_blocks.ir.json"
    assert (
        _run_cli(["dump-ir", str(EXAMPLE), "-o", str(ir_out)]) == 0
    )
    capsys.readouterr()
    doc = json.loads(ir_out.read_text(encoding="utf-8"))
    assert isinstance(doc, list)
    assert [m["name"] for m in doc] == ["sys_cfg", "sys_status", "sys_irq"]
    assert [len(m["registers"]) for m in doc] == [3, 2, 1]


def test_multiblock_normalize_reports_unsupported_explicitly() -> None:
    from regtools.frontend.normalize import normalize_excel

    with pytest.raises(ValueError, match="multi-block"):
        normalize_excel(EXAMPLE, dry_run=True)
