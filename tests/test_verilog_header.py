"""Tests for Verilog header: include-once + `{name}_regfile_* macros."""

from __future__ import annotations

from regtools.backends.rtl import generate_verilog_header, vh_filename
from regtools.backends.rtl.emitter import build_logic_ports, generate_verilog
from regtools.models import BusType, Field, HwAccess, Module, Register, SwAccess
from regtools.validate import ValidationError


def _mod() -> Module:
    return Module(
        name="demo",
        bus=BusType.APB,
        registers=[
            Register(
                name="CTRL",
                base_addr=0,
                offset=0,
                fields=[
                    Field(
                        name="MODE",
                        msb=3,
                        lsb=2,
                        width=2,
                        sw_access=SwAccess.WR,
                        hw_access=HwAccess.R,
                        reset="0",
                    ),
                    Field(
                        name="EN",
                        msb=0,
                        lsb=0,
                        width=1,
                        sw_access=SwAccess.WR,
                        hw_access=HwAccess.R,
                        reset="0",
                    ),
                ],
            ),
            Register(
                name="STATUS",
                base_addr=0,
                offset=4,
                fields=[
                    Field(
                        name="BUSY",
                        msb=0,
                        lsb=0,
                        width=1,
                        sw_access=SwAccess.R,
                        hw_access=HwAccess.WR,
                        reset="0",
                    ),
                ],
            ),
            Register(
                name="WT",
                base_addr=0,
                offset=8,
                fields=[
                    Field(
                        name="DATA",
                        msb=7,
                        lsb=0,
                        width=8,
                        sw_access=SwAccess.WR,
                        hw_access=HwAccess.WR,
                        reset="0",
                    ),
                ],
            ),
        ],
    )


def test_vh_regfile_macros() -> None:
    mod = _mod()
    assert vh_filename(mod) == "demo_rf.vh"
    text = generate_verilog_header(mod)

    assert "`ifndef DEMO_RF_VH" in text
    assert "FULL FANOUT" in text
    assert "5 RF->fabric" in text
    assert "2 fabric->RF" in text

    for macro in (
        "demo_regfile_declare",
        "demo_regfile_input",
        "demo_regfile_output",
        "demo_regfile_ports",
        "demo_regfile_connect",
        "demo_regfile_connect_input",
        "demo_regfile_connect_output",
        "demo_regfile_tieoff",
    ):
        assert f"`define {macro}" in text

    # no old ifdef-role pattern
    assert "`ifdef DEMO_RF_WIRE" not in text

    assert "wire [1:0] ctrl_mode;" in text
    assert "wire ctrl_en;" in text
    assert "wire status_busy;" in text

    assert ", input [1:0] ctrl_mode" in text
    assert ", input ctrl_en" in text
    assert ", input status_busy" not in text

    assert ", output status_busy" in text
    assert ", output [7:0] wt_data" in text
    assert ", output ctrl_en" not in text

    assert ", .ctrl_en(ctrl_en)" in text
    assert ", .status_busy(status_busy)" in text
    assert ", .wt_data(wt_data)" in text

    # connect_input body should not list RF inputs
    block = text.split("`define demo_regfile_connect_input")[1].split("`define")[0]
    assert ".ctrl_en(ctrl_en)" in block
    assert ".status_busy(status_busy)" not in block

    block_out = text.split("`define demo_regfile_connect_output")[1].split("`define")[0]
    assert ".status_busy(status_busy)" in block_out
    assert ".ctrl_en(ctrl_en)" not in block_out

    assert "assign status_busy = 1'b0;" in text
    assert "assign wt_data = 8'b0;" in text


def test_vh_ports_match_rtl_logic_ports() -> None:
    mod = _mod()
    ports = build_logic_ports(mod)
    vh = generate_verilog_header(mod)
    rtl = generate_verilog(mod)
    for port in ports:
        assert f".{port.name}({port.name})" in vh
        assert port.name in rtl


def test_vh_rejects_invalid() -> None:
    bad = Module(name="x", bus=BusType.APB, registers=[])
    try:
        generate_verilog_header(bad)
        raise AssertionError("expected ValidationError")
    except ValidationError:
        pass
