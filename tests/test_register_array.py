"""Tests for register-array support via Excel front-end expansion."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from openpyxl import Workbook

from regtools.cli import main
from regtools.frontend.excel import load_excel
from regtools.load import load_input
from regtools.validate import validate_report

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "array_demo.xlsx"

OLD_HEADERS = [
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
ARRAY_HEADERS = [
    "RegsName",
    "BaseAddr",
    "OffsetAddr",
    "Count",
    "Stride",
    "Fname",
    "Fstart",
    "Fend",
    "Fwidth",
    "AccessType",
    "Freset",
    "Fregtitle",
    "Fregdescription",
]
IPXACT_NS = "http://www.accellera.org/XMLSchema/IPXACT/1685-2014"


def _run_cli(argv: list[str]) -> int:
    try:
        main(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    return 0


def _row(
    reg: str,
    fname: str,
    *,
    off: str = "0",
    base: str = "1000",
    count: object = None,
    stride: object = None,
    msb: int = 0,
    lsb: int = 0,
    width: int = 1,
    access: str = "RF_RW",
    reset: str = "0",
    title: str | None = None,
    desc: str | None = None,
) -> dict[str, object]:
    return {
        "RegsName": reg,
        "BaseAddr": base,
        "OffsetAddr": off,
        "Count": count,
        "Stride": stride,
        "Fname": fname,
        "Fstart": msb,
        "Fend": lsb,
        "Fwidth": width,
        "AccessType": access,
        "Freset": reset,
        "Fregtitle": title,
        "Fregdescription": desc,
    }


def _write_dicts(
    path: Path, rows: list[dict[str, object]], headers: list[str] = ARRAY_HEADERS
) -> Path:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "regs"
    ws.append(headers)
    for row in rows:
        ws.append([row.get(h) for h in headers])
    wb.save(path)
    return path


def _expect_value_error(path: Path, *needles: str) -> str:
    with pytest.raises(ValueError) as exc_info:
        load_excel(path)
    message = str(exc_info.value)
    for needle in needles:
        assert needle in message, (needle, message)
    return message


def test_array_demo_example_expands_to_plain_registers() -> None:
    assert EXAMPLE.is_file()
    mod = load_excel(EXAMPLE, module_name="array_demo")
    assert mod.name == "array_demo"
    assert [r.name for r in mod.registers] == [
        "CH_CTRL0",
        "CH_CTRL1",
        "CH_CTRL2",
        "CH_CTRL3",
        "GLOBAL",
    ]
    assert [r.offset for r in mod.registers] == [0x0, 0x8, 0x10, 0x18, 0x40]
    assert [r.abs_addr for r in mod.registers] == [
        0x40050000,
        0x40050008,
        0x40050010,
        0x40050018,
        0x40050040,
    ]
    for index in range(4):
        reg = mod.registers[index]
        assert reg.title == f"Channel {index} Control"
        assert reg.description == f"Control register for channel {index}"
        assert [(f.name, f.msb, f.lsb, f.width, f.access_type.value, f.reset) for f in reg.fields] == [
            ("MODE", 7, 4, 4, "RF_RW", "A"),
            ("IRQ_CLR", 1, 1, 1, "RF_W1C", "0"),
            ("EN", 0, 0, 1, "RF_RW", "0"),
        ]
    global_reg = mod.registers[4]
    assert global_reg.title == "Global Control"
    assert global_reg.description == "Global control/status"
    assert [(f.name, f.reset) for f in global_reg.fields] == [
        ("STATUS", "0"),
        ("EN", "1"),
    ]
    report = validate_report(mod)
    assert report.ok, report.errors
    assert report.warnings == []


def test_array_defaults_count_1_and_stride_4(tmp_path: Path) -> None:
    # No Count/Stride columns at all -> legacy single register, defaults 1/4.
    plain = _write_dicts(
        tmp_path / "plain.xlsx",
        [_row("REG", "F", msb=3, lsb=0, width=4, reset="5")],
        headers=OLD_HEADERS,
    )
    assert [r.name for r in load_excel(plain).registers] == ["REG"]

    # Columns present but blank -> same defaults.
    blank = _write_dicts(
        tmp_path / "blank.xlsx",
        [_row("REG", "F", count=None, stride=None, msb=3, lsb=0, width=4, reset="5")],
    )
    mod_blank = load_excel(blank)
    assert [r.name for r in mod_blank.registers] == ["REG"]
    assert mod_blank.registers[0].offset == 0

    # Explicit Count=1 / Stride=4 -> same single register.
    explicit = _write_dicts(
        tmp_path / "explicit.xlsx",
        [_row("REG", "F", count=1, stride=4, msb=3, lsb=0, width=4, reset="5")],
    )
    assert load_excel(explicit, module_name="same").to_dict() == load_excel(
        blank, module_name="same"
    ).to_dict()


def test_array_placeholder_and_count_rules(tmp_path: Path) -> None:
    # {n} requires an explicit Count on the first row.
    missing_count = _write_dicts(
        tmp_path / "missing_count.xlsx",
        [_row("CH{n}", "EN", count=None, stride=8)],
    )
    _expect_value_error(
        missing_count,
        "Sheet 'regs' row 2",
        "contains {n}",
        "Count is missing",
    )

    # Explicit Count=1 with {n} is allowed and expands to NAME0.
    count_one = _write_dicts(
        tmp_path / "count_one.xlsx",
        [
            _row(
                "CH{n}",
                "EN",
                count=1,
                stride=8,
                title="Channel {n}",
                desc="Control {n}",
            )
        ],
    )
    mod_one = load_excel(count_one)
    assert [r.name for r in mod_one.registers] == ["CH0"]
    assert mod_one.registers[0].title == "Channel 0"
    assert mod_one.registers[0].description == "Control 0"

    # Count > 1 without {n} is rejected with sheet/row and placeholder hint.
    no_placeholder = _write_dicts(
        tmp_path / "no_placeholder.xlsx",
        [_row("REG", "EN", count=2, stride=4)],
    )
    _expect_value_error(
        no_placeholder,
        "Sheet 'regs' row 2",
        "Count=2",
        "requires {n}",
    )


@pytest.mark.parametrize(
    "bad_count, needle",
    [
        ("0", "positive integer"),
        ("-1", "positive integer"),
        ("abc", "cannot parse Count"),
        (1.5, "Count must be an integer"),
    ],
)
def test_array_invalid_count_errors(
    tmp_path: Path, bad_count: object, needle: str
) -> None:
    path = _write_dicts(
        tmp_path / "bad_count.xlsx",
        [_row("CH{n}", "EN", count=bad_count, stride=8)],
    )
    _expect_value_error(path, "Sheet 'regs' row 2", needle)


@pytest.mark.parametrize(
    "bad_stride, needle",
    [
        ("0", "Stride must be a positive multiple of 4"),
        ("-4", "Stride must be a positive multiple of 4"),
        ("2", "Stride must be a positive multiple of 4"),
        ("3", "Stride must be a positive multiple of 4"),
        ("6", "Stride must be a positive multiple of 4"),
        ("abc", "cannot parse Stride"),
        (1.5, "Stride must be an integer"),
    ],
)
def test_array_invalid_stride_errors(
    tmp_path: Path, bad_stride: object, needle: str
) -> None:
    path = _write_dicts(
        tmp_path / "bad_stride.xlsx",
        [_row("CH{n}", "EN", count=2, stride=bad_stride)],
    )
    _expect_value_error(path, "Sheet 'regs' row 2", needle)


def test_array_field_rows_share_count_and_stride(tmp_path: Path) -> None:
    # First row supplies Count/Stride; following field rows inherit blanks.
    inherited = _write_dicts(
        tmp_path / "inherited.xlsx",
        [
            _row("CH{n}", "MODE", count=4, stride=8, msb=7, lsb=4, width=4, reset="A"),
            _row("CH{n}", "EN", count=None, stride=None, msb=0, lsb=0, width=1),
        ],
    )
    mod = load_excel(inherited)
    assert [r.name for r in mod.registers] == ["CH0", "CH1", "CH2", "CH3"]
    assert [r.offset for r in mod.registers] == [0, 8, 16, 24]
    assert all([f.name for f in r.fields] == ["MODE", "EN"] for r in mod.registers)
    assert all(r.fields[0].reset == "A" for r in mod.registers)
    assert validate_report(mod).ok

    # Explicit mismatching Count/Stride on a later field row is rejected.
    bad_count = _write_dicts(
        tmp_path / "mismatch_count.xlsx",
        [
            _row("CH{n}", "A", count=4, stride=8, msb=1, lsb=1),
            _row("CH{n}", "B", count=3, stride=8, msb=0, lsb=0),
        ],
    )
    _expect_value_error(
        bad_count, "Sheet 'regs' row 3", "Count mismatch", "first 4, got 3"
    )

    bad_stride = _write_dicts(
        tmp_path / "mismatch_stride.xlsx",
        [
            _row("CH{n}", "A", count=4, stride=8, msb=1, lsb=1),
            _row("CH{n}", "B", count=4, stride=16, msb=0, lsb=0),
        ],
    )
    _expect_value_error(
        bad_stride, "Sheet 'regs' row 3", "Stride mismatch", "first 8, got 16"
    )


def test_array_title_and_description_placeholders(tmp_path: Path) -> None:
    path = _write_dicts(
        tmp_path / "titles.xlsx",
        [
            _row(
                "ARR{n}",
                "EN",
                count=2,
                stride=4,
                title="Block {n}",
                desc="Description {n}",
            ),
            _row("FIXED", "EN", title="Static Title", desc="Shared description"),
        ],
    )
    mod = load_excel(path)
    assert [(r.name, r.title, r.description) for r in mod.registers] == [
        ("ARR0", "Block 0", "Description 0"),
        ("ARR1", "Block 1", "Description 1"),
        ("FIXED", "Static Title", "Shared description"),
    ]


def _write_multiblock(
    path: Path, readme_rows: list[list[object]], rows: list[dict[str, object]]
) -> Path:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "readme"
    ws.append(["BLOCK", "OFFSET", "RANGE"])
    for row in readme_rows:
        ws.append(row)
    sh = wb.create_sheet("blk")
    sh.append(ARRAY_HEADERS)
    for row in rows:
        sh.append([row.get(h) for h in ARRAY_HEADERS])
    wb.save(path)
    return path


def test_array_inside_multiblock_range_and_out_of_range(tmp_path: Path) -> None:
    # Array span = (N-1)*Stride + 4 = 3*8 + 4 = 28 = 0x1C; RANGE 0x1C fits exactly.
    fits = _write_multiblock(
        tmp_path / "fits.xlsx",
        [["blk", "40050000", "1C"]],
        [
            _row(
                "CH{n}",
                "EN",
                base=None,
                off="0",
                count=4,
                stride=8,
            )
        ],
    )
    loaded = load_input(fits)
    assert loaded.multi_block is True
    assert loaded.errors == []
    registers = loaded.modules[0].registers
    assert [r.name for r in registers] == ["CH0", "CH1", "CH2", "CH3"]
    assert [r.offset for r in registers] == [0, 8, 16, 24]
    assert all(r.base_addr == 0x40050000 for r in registers)
    assert validate_report(loaded.modules[0]).ok

    # RANGE 0x20 (32): array at offset 8 spans 8..35 > 32 -> out of range.
    too_large = _write_multiblock(
        tmp_path / "too_large.xlsx",
        [["blk", "40050000", "20"]],
        [
            _row(
                "CH{n}",
                "EN",
                base=None,
                off="8",
                count=4,
                stride=8,
            )
        ],
    )
    loaded_bad = load_input(too_large)
    assert loaded_bad.modules == []
    assert any(
        "Sheet 'blk' row 2" in e
        and "CH{n}" in e
        and "array span 28 bytes" in e
        and "outside block RANGE 0x20" in e
        for e in loaded_bad.errors
    )


def test_array_conflicts_reported_by_existing_validation(tmp_path: Path) -> None:
    # Expanded name collides with an explicit register name.
    dup = _write_dicts(
        tmp_path / "dup.xlsx",
        [
            _row("CH{n}", "EN", off="0", count=3, stride=4),
            _row("CH1", "EN", off="40"),
        ],
    )
    mod_dup = load_excel(dup)
    errors = validate_report(mod_dup).errors
    assert any("duplicate register name 'CH1'" in e for e in errors), errors

    # Expanded array element absolute address collides with explicit register.
    collision = _write_dicts(
        tmp_path / "collision.xlsx",
        [
            _row("CH{n}", "EN", off="0", count=3, stride=8),
            _row("OTHER", "EN", off="8"),
        ],
    )
    mod_collision = load_excel(collision)
    errors = validate_report(mod_collision).errors
    assert any(
        "absolute address collision" in e and "CH1" in e and "OTHER" in e
        for e in errors
    ), errors


def test_array_dump_ir_outputs_expanded_plain_registers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "array.ir.json"
    assert _run_cli(["dump-ir", str(EXAMPLE), "-o", str(out)]) == 0
    capsys.readouterr()
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert isinstance(doc, dict)
    assert [r["name"] for r in doc["registers"]] == [
        "CH_CTRL0",
        "CH_CTRL1",
        "CH_CTRL2",
        "CH_CTRL3",
        "GLOBAL",
    ]
    assert [r["offset"] for r in doc["registers"]] == [0, 8, 16, 24, 64]
    assert "Count" not in json.dumps(doc)
    assert "Stride" not in json.dumps(doc)
    assert [f["name"] for f in doc["registers"][3]["fields"]] == [
        "MODE",
        "IRQ_CLR",
        "EN",
    ]


def test_array_generates_all_backends_smoke(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    assert (
        _run_cli(
            [
                "generate",
                str(EXAMPLE),
                "--out",
                str(out),
                "--emit",
                "rtl,c-header,v-header,ral,systemrdl,ipxact",
            ]
        )
        == 0
    )
    capsys.readouterr()
    base = out / "array_demo"
    files = sorted(p.name for p in base.iterdir())
    assert files == [
        "array_demo.rdl",
        "array_demo.xml",
        "array_demo_ahb_rf.v",
        "array_demo_apb_rf.v",
        "array_demo_ral_pkg.sv",
        "array_demo_regs.h",
        "array_demo_rf.vh",
    ]

    apb = (base / "array_demo_apb_rf.v").read_text(encoding="utf-8")
    ahb = (base / "array_demo_ahb_rf.v").read_text(encoding="utf-8")
    for rtl in (apb, ahb):
        assert "ch_ctrl0_sel" in rtl
        assert "ch_ctrl3_sel" in rtl
        assert "ch_ctrl3_mode" in rtl
        assert "ch_ctrl0_en" in rtl
    assert "12'h000" in apb and "12'h018" in apb
    assert "12'h018" in ahb

    c_header = (base / "array_demo_regs.h").read_text(encoding="utf-8")
    assert "ARRAY_DEMO_CH_CTRL0_OFFSET  0x0u" in c_header
    assert "ARRAY_DEMO_CH_CTRL3_OFFSET  0x18u" in c_header
    assert "ARRAY_DEMO_CH_CTRL3_ADDR" in c_header
    assert "ARRAY_DEMO_GLOBAL_OFFSET  0x40u" in c_header

    ral = (base / "array_demo_ral_pkg.sv").read_text(encoding="utf-8")
    for i in range(4):
        assert f"class CH_CTRL{i}_reg extends uvm_reg;" in ral
    assert "class GLOBAL_reg extends uvm_reg;" in ral
    assert "default_map.add_reg(CH_CTRL0, 'h40050000, \"RW\");" in ral
    assert "default_map.add_reg(CH_CTRL3, 'h40050018, \"RW\");" in ral
    assert "default_map.add_reg(GLOBAL, 'h40050040, \"RW\");" in ral

    rdl = (base / "array_demo.rdl").read_text(encoding="utf-8")
    assert "addrmap array_demo {" in rdl
    for i, off in enumerate(("0x0", "0x8", "0x10", "0x18")):
        assert f"}} CH_CTRL{i} @ {off};" in rdl
    assert "} GLOBAL @ 0x40;" in rdl

    root = ET.fromstring((base / "array_demo.xml").read_text(encoding="utf-8"))
    ns = {"ipxact": IPXACT_NS}
    ab = root.find("ipxact:memoryMaps/ipxact:memoryMap/ipxact:addressBlock", ns)
    assert ab is not None
    assert ab.findtext("ipxact:baseAddress", namespaces=ns) == "0x40050000"
    assert ab.findtext("ipxact:range", namespaces=ns) == "0x80"
    regs = ab.findall("ipxact:register", ns)
    assert [
        (r.findtext("ipxact:name", namespaces=ns), r.findtext("ipxact:addressOffset", namespaces=ns))
        for r in regs
    ] == [
        ("CH_CTRL0", "0x0"),
        ("CH_CTRL1", "0x8"),
        ("CH_CTRL2", "0x10"),
        ("CH_CTRL3", "0x18"),
        ("GLOBAL", "0x40"),
    ]
