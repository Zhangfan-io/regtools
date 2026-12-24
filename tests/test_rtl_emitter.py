"""Tests for the Verilog RTL emitter."""

from __future__ import annotations

import pytest

from regtools.backends.rtl import generate_verilog
from regtools.backends.rtl.emitter import bit8_align_lanes
from regtools.models import BusType, Field, HwAccess, Module, Register, SwAccess
from regtools.validate import ValidationError


def _sample_module(bus: BusType) -> Module:
    """Storage+WO, write-through+status (MSB→LSB order)."""
    ctrl = Register(
        name="CTRL",
        base_addr=0x0,
        offset=0x0,
        fields=[
            Field(
                name="PULSE",
                msb=8,
                lsb=8,
                width=1,
                sw_access=SwAccess.W,
                hw_access=HwAccess.R,
                reset="0",
            ),
            Field(
                name="ENABLE",
                msb=0,
                lsb=0,
                width=1,
                sw_access=SwAccess.WR,
                hw_access=HwAccess.R,
                reset="0",
            ),
        ],
    )
    status = Register(
        name="STATUS",
        base_addr=0x0,
        offset=0x4,
        fields=[
            Field(
                name="BUSY",
                msb=31,
                lsb=31,
                width=1,
                sw_access=SwAccess.R,
                hw_access=HwAccess.WR,
                reset="0",
            ),
            Field(
                name="CODE",
                msb=7,
                lsb=0,
                width=8,
                sw_access=SwAccess.WR,
                hw_access=HwAccess.WR,
                reset="0",
            ),
        ],
    )
    return Module(
        name="Demo",
        bus=bus,
        registers=[ctrl, status],
    )


def _extended_module() -> Module:
    """W1C, pulse, and sticky W1C coverage."""
    return Module(
        name="Ext",
        bus=BusType.APB,
        registers=[
            Register(
                name="IRQ",
                base_addr=0,
                offset=0,
                fields=[
                    Field(
                        name="FLAG",
                        msb=1,
                        lsb=1,
                        width=1,
                        sw_access=SwAccess.W1C,
                        hw_access=HwAccess.WR,
                        reset="0",
                    ),
                    Field(
                        name="SOFT",
                        msb=0,
                        lsb=0,
                        width=1,
                        sw_access=SwAccess.W1C,
                        hw_access=HwAccess.R,
                        reset="0",
                    ),
                ],
            ),
            Register(
                name="TRIG",
                base_addr=0,
                offset=4,
                fields=[
                    Field(
                        name="GO",
                        msb=0,
                        lsb=0,
                        width=1,
                        sw_access=SwAccess.W_PULSE,
                        hw_access=HwAccess.R,
                        reset="0",
                    ),
                ],
            ),
        ],
    )


def test_apb_module_basics():
    verilog = generate_verilog(_sample_module(BusType.APB))
    assert "module demo_apb_rf" in verilog
    assert "endmodule" in verilog
    assert "assign ctrl_sel" in verilog
    assert "status_code_wrdata" in verilog
    assert "status_code_WRDATA" not in verilog
    assert "prdata" in verilog
    assert "status_wen" in verilog
    port_section = verilog.split(");")[0]
    port_decls = [
        line.split("//")[0]
        for line in port_section.splitlines()
        if line.strip().startswith(("input ", "output "))
    ]
    assert not any("reg_wr" in d for d in port_decls)


def test_ports_use_four_space_indent_and_align():
    verilog = generate_verilog(_sample_module(BusType.APB))
    assert "\t" not in verilog
    assert "    input  wire        pclk," in verilog
    assert "    input  wire [AW:0] paddr," in verilog
    assert "    output wire [31:0] prdata," in verilog
    # logic ports share the same dir/kind/width columns as bus ports
    assert "    output reg         ctrl_enable," in verilog
    assert "    input  wire        status_busy," in verilog or (
        "    input  wire        status_busy" in verilog
    )
    port_section = verilog.split(");")[0]
    names = []
    for line in port_section.splitlines():
        stripped = line.strip()
        if stripped.startswith(("input ", "output ")):
            # last token before comma is the port name
            body = stripped.split("//")[0].rstrip().rstrip(",")
            names.append((line, body.split()[-1]))
    cols = {line.index(name) for line, name in names}
    assert len(cols) == 1, f"port names not column-aligned: {cols}"


def test_ahb_module_name():
    verilog = generate_verilog(_sample_module(BusType.AHB))
    assert "module demo_ahb_rf" in verilog
    assert "    input  wire        hclk," in verilog


def test_write_through_sel_and_wen_once():
    verilog = generate_verilog(_sample_module(BusType.APB))
    port_section = verilog.split(");")[0]
    assert port_section.count("status_sel") == 1
    assert port_section.count("status_wen") == 1
    assert "status_sel && (|reg_wr)" in verilog
    assert "status_wen ? pwdata" in verilog


def test_ahb_includes_last_field_in_hrdata():
    verilog = generate_verilog(_sample_module(BusType.AHB))
    mux = verilog[verilog.index("assign hrdata") :]
    assert "status_code" in mux
    assert "status_busy" in mux


def test_ahb_cs_requires_htrans():
    verilog = generate_verilog(_sample_module(BusType.AHB))
    assert "reg_cs <= hsel & hreadyin & htrans[1]" in verilog
    # Byte/halfword HADDR[1:0] must not prevent word-aligned register selection.
    assert "reg_addr <= haddr & 12'hFFC;" in verilog
    assert "AHB-Lite" in verilog
    assert "hresp = 2'b00" in verilog
    assert "hsize==2" in verilog


def test_byte_lane_helper():
    lanes = bit8_align_lanes(15, 0, 16, "ctrl_val", "pwdata")
    assert [l.wr_idx for l in lanes] == [0, 1]
    assert lanes[0].lhs == "ctrl_val[7:0]"
    assert lanes[0].rhs == "pwdata[7:0]"
    assert lanes[1].lhs == "ctrl_val[15:8]"
    assert lanes[1].rhs == "pwdata[15:8]"

    mid = bit8_align_lanes(11, 4, 8, "f", "pwdata")
    assert [l.wr_idx for l in mid] == [0, 1]
    assert mid[0].lhs == "f[3:0]"
    assert mid[0].rhs == "pwdata[7:4]"
    assert mid[1].lhs == "f[7:4]"
    assert mid[1].rhs == "pwdata[11:8]"

    single = bit8_align_lanes(8, 8, 1, "bit", "pwdata")
    assert len(single) == 1
    assert single[0].wr_idx == 1
    assert single[0].lhs == "bit"
    assert single[0].rhs == "pwdata[8]"


def test_ahb_header_marks_ahblite():
    verilog = generate_verilog(_sample_module(BusType.AHB))
    assert "AHB-Lite" in verilog
    assert "HTRANS[1]" in verilog
    assert "HBURST ignored" in verilog


def test_storage_merged_per_register():
    verilog = generate_verilog(_sample_module(BusType.APB))
    idx = verilog.index("ctrl_pulse <=")
    block = verilog[idx - 200 : idx + 400]
    assert "ctrl_enable <=" in block


def test_w1c_pulse_sticky():
    verilog = generate_verilog(_extended_module())
    assert "irq_flag_set" in verilog
    assert "irq_flag_clr" in verilog
    # HW set has priority over SW clear in the same cycle
    assert "(irq_flag & ~irq_flag_clr) | irq_flag_set" in verilog
    assert "trig_go <= 1'h0" in verilog


def test_apb_pslverr_tied_low():
    verilog = generate_verilog(_sample_module(BusType.APB))
    assert "pslverr = 1'b0" in verilog
    assert "dec_miss" not in verilog


def test_ahb_hresp_okay():
    """AHB-Lite always drives HRESP OKAY."""
    verilog = generate_verilog(_sample_module(BusType.AHB))
    assert "hresp = 2'b00" in verilog
    assert "pslverr" not in verilog


def test_hw_status_async_comment():
    verilog = generate_verilog(_sample_module(BusType.APB))
    assert "async from HW" in verilog


def test_reserved_comments():
    verilog = generate_verilog(_sample_module(BusType.APB))
    assert "reserved:" in verilog


def test_invalid_module_rejected_by_emitter():
    bad = Module(
        name="Bad",
        bus=BusType.APB,
        registers=[
            Register(
                name="R0",
                base_addr=0,
                offset=0,
                fields=[
                    Field(
                        name="A",
                        msb=0,
                        lsb=0,
                        width=1,
                        sw_access=SwAccess.WR,
                        hw_access=HwAccess.R,
                        reset="0",
                    ),
                    Field(
                        name="B",
                        msb=0,
                        lsb=0,
                        width=1,
                        sw_access=SwAccess.WR,
                        hw_access=HwAccess.R,
                        reset="0",
                    ),
                ],
            )
        ],
    )
    with pytest.raises(ValidationError):
        generate_verilog(bad)
