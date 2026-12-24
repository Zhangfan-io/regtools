"""Tests for the UVM 1.2 RAL (.sv package) backend."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from regtools.backends.ral import (
    UVM_ACCESS,
    UVM_IS_RAND,
    UVM_VOLATILE,
    field_individually_accessible,
    generate_ral,
    ral_block_name,
    ral_filename,
    ral_package_name,
    ral_reg_class_name,
    register_map_rights,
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


def test_ral_access_mapping_covers_all_seven_access_types() -> None:
    assert set(UVM_ACCESS) == set(AccessType)
    assert UVM_ACCESS == {
        AccessType.RF_RW: "RW",
        AccessType.RF_WO: "WO",
        AccessType.RF_W1C: "W1C",
        AccessType.RF_PULSE: "WO",
        AccessType.RF_STICKY: "W1C",
        AccessType.EXT_STATUS: "RO",
        AccessType.EXT_WT: "RW",
    }
    assert UVM_VOLATILE == {
        AccessType.RF_RW: 0,
        AccessType.RF_WO: 0,
        AccessType.RF_W1C: 0,
        AccessType.RF_PULSE: 1,
        AccessType.RF_STICKY: 1,
        AccessType.EXT_STATUS: 1,
        AccessType.EXT_WT: 1,
    }
    assert UVM_IS_RAND[AccessType.EXT_STATUS] == 0
    assert all(
        UVM_IS_RAND[at] == 1 for at in AccessType if at is not AccessType.EXT_STATUS
    )


def test_ral_naming_helpers() -> None:
    mod = _access_kinds()
    assert ral_filename(mod) == "access_kinds_ral_pkg.sv"
    assert ral_package_name(mod) == "access_kinds_ral_pkg"
    assert ral_block_name(mod) == "access_kinds_reg_block"
    assert ral_reg_class_name(mod.registers[0]) == "CTRL_reg"

    upper = _module(
        Register(
            name="CTRL",
            base_addr=0,
            offset=0,
            fields=[_field("EN", 0, 0, AccessType.RF_RW)],
        ),
        name="MyIp",
    )
    assert ral_filename(upper) == "myip_ral_pkg.sv"
    assert ral_package_name(upper) == "myip_ral_pkg"
    assert ral_block_name(upper) == "myip_reg_block"
    text = generate_ral(upper)
    assert "package myip_ral_pkg;" in text
    assert "class myip_reg_block extends uvm_reg_block;" in text
    assert "class CTRL_reg extends uvm_reg;" in text


def test_access_kinds_package_structure_and_branding() -> None:
    mod = _access_kinds()
    text = generate_ral(mod)

    lines = text.splitlines()
    assert lines[0] == "//" + "=" * 76
    assert lines[1] == f"//  {BANNER_LINE}"
    assert lines[2] == f"//  {LEGAL_LINE}"
    assert lines[3] == f"//  {DO_NOT_EDIT}"
    for needle in (
        "regtools v1.1.0",
        REPO_URL,
        AUTHOR,
        "Copyright (c) 2026 zhangfan",
        "SPDX-License-Identifier: MIT",
        "do not edit",
    ):
        assert needle in text
    assert "\t" not in text
    assert not text.endswith("\n\n")

    # Self-contained package: only uvm_pkg is imported, UVM macros included.
    assert "`ifndef ACCESS_KINDS_RAL_PKG_SV" in text
    assert "`define ACCESS_KINDS_RAL_PKG_SV" in text
    assert "package access_kinds_ral_pkg;" in text
    assert "import uvm_pkg::*;" in text
    assert '`include "uvm_macros.svh"' in text
    assert len(re.findall(r"^\s*import\s+", text, re.M)) == 1
    assert text.rstrip().endswith("`endif  // ACCESS_KINDS_RAL_PKG_SV")
    assert "endpackage" in text

    # One uvm_reg class per register, one block, minimal APB + AHB-Lite +
    # AXI4-Lite items/adapters (fixed three-bus package).
    for reg_name in ("CTRL", "IRQ", "PULSE", "STATUS", "WT"):
        assert f"class {reg_name}_reg extends uvm_reg;" in text
        assert f"`uvm_object_utils({reg_name}_reg)" in text
    assert "class access_kinds_reg_block extends uvm_reg_block;" in text
    assert "class access_kinds_apb_bus_item extends uvm_sequence_item;" in text
    assert "class access_kinds_apb_adapter extends uvm_reg_adapter;" in text
    assert "class access_kinds_ahb_bus_item extends uvm_sequence_item;" in text
    assert "class access_kinds_ahb_adapter extends uvm_reg_adapter;" in text
    assert "class access_kinds_axi4lite_bus_item extends uvm_sequence_item;" in text
    assert "class access_kinds_axi4lite_adapter extends uvm_reg_adapter;" in text
    class_lines = re.findall(r"^\s*class \w+ extends \w+;", text, re.M)
    assert len(class_lines) == 12  # 5 regs + block + 3 bus items + 3 adapters

    # Constructor style: 32-bit register + UVM_NO_COVERAGE; block has no width arg.
    assert text.count("super.new(name, 32, UVM_NO_COVERAGE);") == 5
    assert "super.new(name, UVM_NO_COVERAGE);" in text
    assert text.count("super.new(name, UVM_NO_COVERAGE);") == 1


def test_access_kinds_fields_configured_from_ir() -> None:
    mod = _access_kinds()
    text = generate_ral(mod)

    # rand uvm_reg_field handles named exactly as the IR field names.
    for field_name in ("WO", "EN", "STICKY", "FLAG", "GO", "BUSY", "DATA"):
        assert f"rand uvm_reg_field {field_name};" in text

    expected = [
        "WO.configure(this, 2, 16, \"WO\", 0, 'h0, 1, 1, 1);",
        "EN.configure(this, 1, 0, \"RW\", 0, 'h0, 1, 1, 1);",
        "STICKY.configure(this, 1, 8, \"W1C\", 1, 'h0, 1, 1, 1);",
        "FLAG.configure(this, 1, 0, \"W1C\", 0, 'h0, 1, 1, 1);",
        "GO.configure(this, 1, 0, \"WO\", 1, 'h0, 1, 1, 1);",
        "BUSY.configure(this, 1, 0, \"RO\", 1, 'h0, 1, 0, 1);",
        "DATA.configure(this, 8, 0, \"RW\", 1, 'h0, 1, 1, 1);",
    ]
    for line in expected:
        assert line in text
    configure_lines = re.findall(
        r"^\s*\w+\.configure\(this, \d+, \d+, \"\w+\", [01], 'h[0-9A-F]+, [01], [01], [01]\);",
        text,
        re.M,
    )
    assert len(configure_lines) == 7


def test_access_kinds_block_uses_absolute_addresses_and_rights() -> None:
    mod = _access_kinds()
    text = generate_ral(mod)

    assert (
        'default_map = create_map("default_map", \'h0, 4, UVM_LITTLE_ENDIAN);'
        in text
    )
    for name in ("CTRL", "IRQ", "PULSE", "STATUS", "WT"):
        assert f'{name} = {name}_reg::type_id::create("{name}");' in text
        assert f"{name}.configure(this);" in text
        assert f"{name}.build();" in text
    assert "lock_model();" in text

    # Map base is 'h0; add_reg addresses are absolute (base_addr + offset),
    # matching the C header *_ADDR macros. Rights follow register semantics.
    expected = {
        "CTRL": (0x10000, "RW"),
        "IRQ": (0x10004, "RW"),
        "PULSE": (0x10008, "WO"),
        "STATUS": (0x1000C, "RO"),
        "WT": (0x10010, "RW"),
    }
    found = {
        m.group(1): (int(m.group(2), 16), m.group(3))
        for m in re.finditer(
            r"default_map\.add_reg\((\w+), 'h([0-9A-F]+), \"(RW|RO|WO)\"\);",
            text,
        )
    }
    assert found == expected
    assert "default_map.add_reg(CTRL, 'h10000, \"RW\");" in text
    assert "default_map.add_reg(PULSE, 'h10008, \"WO\");" in text
    assert "default_map.add_reg(STATUS, 'h1000C, \"RO\");" in text


def test_access_kinds_adapters_are_self_contained() -> None:
    mod = _access_kinds()
    text = generate_ral(mod)

    # Self-contained minimal bus items.
    assert "rand bit [31:0] addr;" in text
    assert "rand bit [31:0] data;" in text
    assert "rand bit        write;" in text
    assert "rand bit [3:0]  strb;" in text
    assert "rand bit [2:0]  size;    // HSIZE: 3'b010 = 32-bit word" in text

    # APB, AHB-Lite and AXI4-Lite adapters (word-only).
    assert text.count("supports_byte_enable = 0;") == 3
    assert len(re.findall(r"provides_responses\s*=\s*0;", text)) == 3
    assert (
        text.count(
            "virtual function uvm_sequence_item reg2bus(const ref uvm_reg_bus_op rw);"
        )
        == 3
    )
    assert (
        text.count(
            "virtual function void bus2reg(uvm_sequence_item bus_item, "
            "ref uvm_reg_bus_op rw);"
        )
        == 3
    )
    assert text.count("$cast(item, bus_item)") == 3
    assert text.count("rw.status = UVM_IS_OK;") == 3
    assert text.count("item.addr  = rw.addr[31:0];") == 3
    assert text.count("item.data  = rw.data[31:0];") == 3
    assert text.count("item.write = (rw.kind == UVM_WRITE);") == 3
    assert text.count("item.strb  = (rw.kind == UVM_WRITE) ? 4'hF : 4'h0;") == 2
    assert "item.size  = 3'b010;" in text
    assert "UVM_READ" in text
    # AXI4-Lite adapter uses the same UVM RAL pattern with an AXI-specific item.
    assert (
        "`uvm_fatal(\"ACCESS_KINDS_AXI4LITE_ADAPTER\", "
        "\"bus2reg: bus_item is not of type access_kinds_axi4lite_bus_item\")"
        in text
    )


def test_shared_byte_fields_and_reset_values() -> None:
    mod = _module(
        Register(
            name="MIX",
            base_addr=0x40000000,
            offset=0x10,
            fields=[
                _field("MODE", 7, 4, AccessType.RF_RW, "A"),
                _field("EN", 3, 0, AccessType.RF_RW, "1"),
            ],
        ),
        Register(
            name="STAT",
            base_addr=0x40000000,
            offset=0x14,
            fields=[_field("BUSY", 0, 0, AccessType.EXT_STATUS, "1")],
        ),
        Register(
            name="CMD",
            base_addr=0x40000000,
            offset=0x18,
            fields=[_field("GO", 0, 0, AccessType.RF_PULSE, "0")],
        ),
        Register(
            name="DATA",
            base_addr=0x40000000,
            offset=0x1C,
            fields=[
                _field("BYTE1", 15, 8, AccessType.EXT_WT, "5A"),
                _field("BYTE0", 7, 0, AccessType.RF_WO, "0"),
            ],
        ),
    )
    text = generate_ral(mod)

    # Shared byte lane -> individually_accessible=0; nil reset keeps hex value.
    assert "MODE.configure(this, 4, 4, \"RW\", 0, 'hA, 1, 1, 0);" in text
    assert "EN.configure(this, 4, 0, \"RW\", 0, 'h1, 1, 1, 0);" in text
    assert "BUSY.configure(this, 1, 0, \"RO\", 1, 'h1, 1, 0, 1);" in text
    assert "GO.configure(this, 1, 0, \"WO\", 1, 'h0, 1, 1, 1);" in text
    # Exclusive byte lanes -> individually_accessible=1.
    assert "BYTE1.configure(this, 8, 8, \"RW\", 1, 'h5A, 1, 1, 1);" in text
    assert "BYTE0.configure(this, 8, 0, \"WO\", 0, 'h0, 1, 1, 1);" in text

    # Register-level map rights.
    assert register_map_rights(mod.registers[1]) == "RO"
    assert register_map_rights(mod.registers[2]) == "WO"
    assert register_map_rights(mod.registers[3]) == "RW"
    assert (
        field_individually_accessible(
            mod.registers[0], mod.registers[0].fields[0]
        )
        is False
    )
    assert (
        field_individually_accessible(
            mod.registers[3], mod.registers[3].fields[0]
        )
        is True
    )


def test_multiple_base_addrs_use_absolute_addresses() -> None:
    mod = _module(
        Register(
            name="R0",
            base_addr=0x40000000,
            offset=0x10,
            fields=[_field("A", 0, 0, AccessType.RF_RW)],
        ),
        Register(
            name="R1",
            base_addr=0x40001004,
            offset=0x08,
            fields=[_field("B", 0, 0, AccessType.RF_RW)],
        ),
        name="multi_base",
    )
    text = generate_ral(mod)
    # RAL addresses are raw absolute addresses, not reg.offset or decode_addr.
    assert "default_map.add_reg(R0, 'h40000010, \"RW\");" in text
    assert "default_map.add_reg(R1, 'h4000100C, \"RW\");" in text
    assert (
        'default_map = create_map("default_map", \'h0, 4, UVM_LITTLE_ENDIAN);'
        in text
    )


def test_generate_ral_rejects_invalid_module() -> None:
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
        generate_ral(bad)


def test_excel_example_sramc_ral_smoke() -> None:
    xlsx = EXAMPLES / "SRAMC_registers.xlsx"
    if not xlsx.is_file():
        pytest.skip("examples missing")
    mod = load_module(xlsx, module_name="sramc")
    text = generate_ral(mod)
    assert "package sramc_ral_pkg;" in text
    assert "class sramc_reg_block extends uvm_reg_block;" in text
    assert "class RAMCFG_M4CR_reg extends uvm_reg;" in text
    assert "class RAMCFG_M4IER_reg extends uvm_reg;" in text
    assert "default_map.add_reg(RAMCFG_M4CR, 'h40052400, \"RW\");" in text
    assert "default_map.add_reg(RAMCFG_M4IER, 'h40052404, \"RW\");" in text
    assert len(re.findall(r"class \w+_reg extends uvm_reg;", text)) == 14


def test_cli_emit_ral_only(tmp_path: Path) -> None:
    ir = EXAMPLES / "access_kinds.ir.json"
    if not ir.is_file():
        pytest.skip("examples missing")
    out = tmp_path / "out"
    _run_cli(["generate", str(ir), "--out", str(out), "--emit", "ral"])
    folder = out / "access_kinds"
    assert sorted(p.name for p in folder.iterdir()) == ["access_kinds_ral_pkg.sv"]
    got = (folder / "access_kinds_ral_pkg.sv").read_text(encoding="utf-8")
    assert got == generate_ral(load_module(ir))


def test_cli_default_generate_includes_ral(tmp_path: Path) -> None:
    ir = EXAMPLES / "access_kinds.ir.json"
    if not ir.is_file():
        pytest.skip("examples missing")
    out = tmp_path / "out"
    _run_cli(["generate", str(ir), "--out", str(out)])
    names = sorted(p.name for p in (out / "access_kinds").iterdir())
    assert names == [
        "access_kinds_ahb_rf.v",
        "access_kinds_apb_rf.v",
        "access_kinds_ral_pkg.sv",
        "access_kinds_regs.h",
        "access_kinds_rf.vh",
    ]
