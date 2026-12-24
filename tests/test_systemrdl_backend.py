"""Tests for the SystemRDL 2.0 (.rdl) export backend."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from regtools.backends.systemrdl import (
    RDL_COMMENTS,
    RDL_FIELD_ACCESS,
    generate_systemrdl,
    rdl_addrmap_name,
    rdl_filename,
)
from regtools.branding import AUTHOR, BANNER_LINE, DO_NOT_EDIT, LEGAL_LINE, REPO_URL
from regtools.cli import main
from regtools.load import load_module
from regtools.models import (
    AccessType,
    BusType,
    Field,
    Module,
    Register,
    access_type_to_pair,
)
from regtools.validate import ValidationError

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
GOLDEN = ROOT / "tests" / "golden"

_FIELD_RE = re.compile(
    r"field \{(?P<body>.*?)\} (?P<name>[A-Za-z_]\w*)\[(?P<msb>\d+):(?P<lsb>\d+)\];",
    re.S,
)


def _run_cli(argv: list[str]) -> None:
    try:
        main(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        if code != 0:
            raise AssertionError(f"cli exited {code}: {argv}") from exc


def _field(
    name: str,
    msb: int,
    lsb: int,
    access: AccessType,
    reset: str = "0",
) -> Field:
    sw, hw = access_type_to_pair(access)
    return Field(
        name=name,
        msb=msb,
        lsb=lsb,
        width=msb - lsb + 1,
        sw_access=sw,
        hw_access=hw,
        reset=reset,
    )


def _module(*registers: Register, name: str = "demo") -> Module:
    return Module(
        name=name,
        bus=BusType.APB,
        registers=list(registers),
        data_width=32,
        addr_width=12,
    )


def _access_kinds():
    path = EXAMPLES / "access_kinds.ir.json"
    if not path.is_file():
        pytest.skip("examples missing")
    return load_module(path)


def _parse_fields(text: str) -> dict[str, dict[str, object]]:
    out: dict[str, dict[str, object]] = {}
    for match in _FIELD_RE.finditer(text):
        props: dict[str, object] = {
            "msb": int(match.group("msb")),
            "lsb": int(match.group("lsb")),
        }
        for raw in match.group("body").splitlines():
            line = raw.strip()
            if not line or line.startswith("//"):
                continue
            key, _, value = line.partition("=")
            props[key.strip()] = value.strip().rstrip(";")
        out[match.group("name")] = props
    return out


def test_rdl_access_mapping_covers_all_seven_access_types() -> None:
    assert set(RDL_FIELD_ACCESS) == set(AccessType)

    def props(access: AccessType) -> tuple:
        p = RDL_FIELD_ACCESS[access]
        return (p.sw, p.hw, p.onwrite, p.precedence, p.singlepulse)

    assert props(AccessType.RF_RW) == ("rw", "r", None, None, False)
    assert props(AccessType.RF_WO) == ("w", "r", None, None, False)
    # SystemRDL 2.0 sw has no w1c/rw1c: use sw=rw + onwrite=woclr.
    assert props(AccessType.RF_W1C) == ("rw", "r", "woclr", None, False)
    assert props(AccessType.RF_PULSE) == ("w", "r", None, None, True)
    assert props(AccessType.RF_STICKY) == ("rw", "rw", "woclr", "hw", False)
    assert props(AccessType.EXT_STATUS) == ("r", "rw", None, None, False)
    assert props(AccessType.EXT_WT) == ("rw", "rw", None, None, False)
    assert set(RDL_COMMENTS) == {
        AccessType.RF_PULSE,
        AccessType.RF_STICKY,
        AccessType.EXT_STATUS,
        AccessType.EXT_WT,
    }


def test_rdl_naming_and_branding() -> None:
    mod = _access_kinds()
    assert rdl_filename(mod) == "access_kinds.rdl"
    assert rdl_addrmap_name(mod) == "access_kinds"

    upper = _module(
        Register(
            name="CTRL",
            base_addr=0,
            offset=0,
            fields=[_field("EN", 0, 0, AccessType.RF_RW)],
        ),
        name="MyIp",
    )
    assert rdl_filename(upper) == "myip.rdl"
    assert rdl_addrmap_name(upper) == "myip"
    assert "addrmap myip {" in generate_systemrdl(upper)

    text = generate_systemrdl(mod)
    lines = text.splitlines()
    assert lines[0] == "//" + "=" * 76
    assert lines[1] == f"//  {BANNER_LINE}"
    assert lines[2] == f"//  {LEGAL_LINE}"
    assert lines[3] == f"//  {DO_NOT_EDIT}"
    for needle in (
        "regtools v1.2.0",
        REPO_URL,
        AUTHOR,
        "Copyright (c) 2026 zhangfan",
        "SPDX-License-Identifier: MIT",
        "do not edit",
    ):
        assert needle in text
    assert "\t" not in text
    assert "{{" not in text and "{%" not in text
    assert text.endswith("};\n")
    assert "SystemRDL 2.0: access_kinds.rdl" in text


def test_access_kinds_rdl_fields_registers_and_relative_addresses() -> None:
    mod = _access_kinds()
    text = generate_systemrdl(mod)

    # Relative offsets (BaseAddr 0x10000 + offset); not absolute addresses.
    assert "BaseAddr 0x10000" in text
    assert "not absolute" in text
    for reg_name, offset in (
        ("CTRL", "0x0"),
        ("IRQ", "0x4"),
        ("PULSE", "0x8"),
        ("STATUS", "0xC"),
        ("WT", "0x10"),
    ):
        assert f"}} {reg_name} @ {offset};" in text
    assert len(re.findall(r"\breg \{", text)) == 5
    assert text.count("regwidth = 32;") == 5

    fields = _parse_fields(text)
    assert fields == {
        "WO": {"msb": 17, "lsb": 16, "sw": "w", "hw": "r", "reset": "0x0"},
        "EN": {"msb": 0, "lsb": 0, "sw": "rw", "hw": "r", "reset": "0x0"},
        "STICKY": {
            "msb": 8,
            "lsb": 8,
            "sw": "rw",
            "hw": "rw",
            "onwrite": "woclr",
            "precedence": "hw",
            "reset": "0x0",
        },
        "FLAG": {
            "msb": 0,
            "lsb": 0,
            "sw": "rw",
            "hw": "r",
            "onwrite": "woclr",
            "reset": "0x0",
        },
        "GO": {
            "msb": 0,
            "lsb": 0,
            "sw": "w",
            "hw": "r",
            "singlepulse": "true",
            "reset": "0x0",
        },
        "BUSY": {"msb": 0, "lsb": 0, "sw": "r", "hw": "rw", "reset": "0x0"},
        "DATA": {"msb": 7, "lsb": 0, "sw": "rw", "hw": "rw", "reset": "0x0"},
    }
    # Non-obvious mappings carry explanatory comments.
    for comment in RDL_COMMENTS.values():
        assert f"// {comment}" in text
    # SystemRDL sw is not given non-standard w1c/rw1c access values.
    assert "sw = w1c" not in text
    assert "sw = rw1c" not in text


def test_rdl_multi_base_addrs_use_nested_addrmaps() -> None:
    mod = _module(
        Register(
            name="R0",
            base_addr=0x40000000,
            offset=0x10,
            fields=[_field("A", 7, 4, AccessType.RF_RW, "A")],
        ),
        Register(
            name="R1",
            base_addr=0x40001000,
            offset=0x04,
            fields=[_field("B", 7, 0, AccessType.RF_WO, "5A")],
        ),
        name="multi",
    )
    text = generate_systemrdl(mod)
    assert "addrmap multi {" in text
    assert "min BaseAddr 0x40000000" in text
    assert "addrmap {" in text
    assert "} base_40000000 @ 0x0;" in text
    assert "} base_40001000 @ 0x1000;" in text
    assert "} R0 @ 0x10;" in text
    assert "} R1 @ 0x4;" in text
    fields = _parse_fields(text)
    assert fields["A"]["reset"] == "0xA"
    assert fields["B"] == {
        "msb": 7,
        "lsb": 0,
        "sw": "w",
        "hw": "r",
        "reset": "0x5A",
    }


def test_rdl_field_ranges_and_reset_literals() -> None:
    mod = _module(
        Register(
            name="CFG",
            base_addr=0x1000,
            offset=0,
            fields=[
                _field("MODE", 7, 4, AccessType.RF_RW, "A"),
                _field("EN", 3, 0, AccessType.RF_RW, "0xF"),
            ],
        )
    )
    text = generate_systemrdl(mod)
    fields = _parse_fields(text)
    assert fields["MODE"] == {
        "msb": 7,
        "lsb": 4,
        "sw": "rw",
        "hw": "r",
        "reset": "0xA",
    }
    assert fields["EN"] == {
        "msb": 3,
        "lsb": 0,
        "sw": "rw",
        "hw": "r",
        "reset": "0xF",
    }
    assert "} MODE[7:4];" in text
    assert "} EN[3:0];" in text


def test_sramc_excel_example_rdl_smoke() -> None:
    xlsx = EXAMPLES / "SRAMC_registers.xlsx"
    if not xlsx.is_file():
        pytest.skip("examples missing")
    mod = load_module(xlsx, module_name="sramc")
    text = generate_systemrdl(mod)
    assert "addrmap sramc {" in text
    assert "} RAMCFG_M4CR @ 0x0;" in text
    assert "} RAMCFG_M4IER @ 0x4;" in text
    assert len(re.findall(r"\breg \{", text)) == 14


def test_generate_systemrdl_rejects_invalid_module() -> None:
    bad = _module(
        Register(
            name="R0",
            base_addr=0,
            offset=0,
            fields=[
                _field("A", 0, 0, AccessType.RF_RW),
                _field("B", 0, 0, AccessType.RF_RW),
            ],
        )
    )
    with pytest.raises(ValidationError):
        generate_systemrdl(bad)


def test_cli_emit_systemrdl_only(tmp_path: Path) -> None:
    ir = EXAMPLES / "access_kinds.ir.json"
    if not ir.is_file():
        pytest.skip("examples missing")
    out = tmp_path / "out"
    _run_cli(["generate", str(ir), "--out", str(out), "--emit", "systemrdl"])
    folder = out / "access_kinds"
    assert sorted(p.name for p in folder.iterdir()) == ["access_kinds.rdl"]
    got = (folder / "access_kinds.rdl").read_text(encoding="utf-8")
    assert got == generate_systemrdl(load_module(ir))


def test_cli_check_with_explicit_systemrdl_golden() -> None:
    ir = EXAMPLES / "access_kinds.ir.json"
    if not ir.is_file():
        pytest.skip("examples missing")
    gold = GOLDEN / "access_kinds"
    if not (gold / "access_kinds.rdl").is_file():
        pytest.skip("systemrdl golden missing")
    _run_cli(
        [
            "check",
            str(ir),
            "--golden",
            str(gold),
            "--emit",
            "systemrdl",
        ]
    )
