"""Tests for the AXI4-Lite bus: BusType/CLI aliases, RTL backend, RAL and golden."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from regtools.backends.c_header import generate_c_header
from regtools.backends.ral import generate_ral
from regtools.backends.rtl import (
    generate_verilog,
    rtl_modules_for_emit,
    verilog_filename,
)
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

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
GOLDEN = ROOT / "tests" / "golden" / "access_kinds"
AXI_GOLDEN = GOLDEN / "access_kinds_axi4lite_rf.v"
RAL_GOLDEN = GOLDEN / "access_kinds_ral_pkg.sv"


def _run_cli(argv: list[str]) -> None:
    try:
        main(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        if code != 0:
            raise AssertionError(f"cli exited {code}: {argv}") from exc


def _access_kinds():
    path = EXAMPLES / "access_kinds.ir.json"
    if not path.is_file():
        pytest.skip("examples missing")
    return load_module(path)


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


def test_bus_type_axi4lite_aliases_and_ir_roundtrip() -> None:
    assert BusType.AXI4LITE.value == "axi4lite"
    for alias in (
        "axi4-lite",
        "axi4lite",
        "axi4_lite",
        "AXI4-LITE",
        "AXI4LITE",
        "axil",
        "AXIL",
        "axi-lite",
        "axilite",
        "axi4",
        "axi",
    ):
        assert BusType.parse(alias) is BusType.AXI4LITE, alias
    assert BusType.parse("apb") is BusType.APB
    assert BusType.parse("ahb") is BusType.AHB
    with pytest.raises(ValueError, match="unsupported bus"):
        BusType.parse("wishbone")

    mod = Module(
        name="demo",
        bus=BusType.AXI4LITE,
        registers=[
            Register(
                name="CTRL",
                base_addr=0,
                offset=0,
                fields=[_field("EN", 0, 0, AccessType.RF_RW)],
            )
        ],
    )
    data = mod.to_dict()
    assert data["bus"] == "axi4lite"
    assert Module.from_dict(data).bus is BusType.AXI4LITE

    # JSON bus spelling alias also normalizes through Module.from_dict.
    data_alias = dict(data, bus="axi4-lite")
    assert Module.from_dict(data_alias).bus is BusType.AXI4LITE


def test_rtl_modules_for_emit_keeps_default_and_selects_axi4lite() -> None:
    mod = _access_kinds()
    default = rtl_modules_for_emit(mod)
    assert [m.bus for m in default] == [BusType.APB, BusType.AHB]
    assert [verilog_filename(m) for m in default] == [
        "access_kinds_apb_rf.v",
        "access_kinds_ahb_rf.v",
    ]
    for alias in ("axi4-lite", "axi4lite", "axil", "AXI4_LITE"):
        only = rtl_modules_for_emit(mod, alias)
        assert [m.bus for m in only] == [BusType.AXI4LITE]
        assert verilog_filename(only[0]) == "access_kinds_axi4lite_rf.v"


def test_axi4lite_golden_and_port_contract() -> None:
    mod = _access_kinds()
    rtl_mod = rtl_modules_for_emit(mod, "axi4-lite")[0]
    text = generate_verilog(rtl_mod)

    assert AXI_GOLDEN.is_file(), f"missing golden: {AXI_GOLDEN}"
    assert text == AXI_GOLDEN.read_text(encoding="utf-8")

    assert "module access_kinds_axi4lite_rf #(" in text
    assert "Bus: axi4lite" in text
    assert "Bus: AXI4-Lite slave" in text

    port_section = text.split("\n);", 1)[0]
    port_decls: dict[str, str] = {}
    for raw in port_section.splitlines():
        line = raw.split("//")[0].strip().rstrip(",")
        if not line.startswith(("input ", "output ")):
            continue
        name = line.split()[-1]
        port_decls[name] = line

    expected = {
        "aclk": "input  wire        aclk",
        "aresetn": "input  wire        aresetn",
        "awaddr": "input  wire [AW:0] awaddr",
        "awvalid": "input  wire        awvalid",
        "awready": "output wire        awready",
        "wdata": "input  wire [DW:0] wdata",
        "wstrb": "input  wire  [3:0] wstrb",
        "wvalid": "input  wire        wvalid",
        "wready": "output wire        wready",
        "bresp": "output wire  [1:0] bresp",
        "bvalid": "output wire        bvalid",
        "bready": "input  wire        bready",
        "araddr": "input  wire [AW:0] araddr",
        "arvalid": "input  wire        arvalid",
        "arready": "output wire        arready",
        "rdata": "output wire [31:0] rdata",
        "rresp": "output wire  [1:0] rresp",
        "rvalid": "output wire        rvalid",
        "rready": "input  wire        rready",
    }
    for name, decl in expected.items():
        assert name in port_decls, f"missing AXI port {name}"
        assert port_decls[name] == decl, (name, port_decls[name])

    # Existing logic ports are still present alongside the AXI4-Lite bus ports.
    for name in (
        "ctrl_wo",
        "ctrl_en",
        "irq_sticky_set",
        "irq_sticky",
        "irq_flag",
        "pulse_go",
        "status_busy",
        "wt_sel",
        "wt_wen",
        "wt_data_wrdata",
        "wt_data",
    ):
        assert name in port_decls, f"missing logic port {name}"

    # No APB / AHB-Lite bus port leaks into the AXI4-Lite variant.
    for legacy in (
        "pclk",
        "prstn",
        "paddr",
        "psel",
        "penable",
        "pwrite",
        "pwdata",
        "pstrb",
        "pready",
        "pslverr",
        "prdata",
        "hclk",
        "hrstn",
        "hsel",
        "haddr",
        "hwdata",
        "hburst",
        "hsize",
        "htrans",
        "hwrite",
        "hreadyin",
        "hreadyout",
        "hresp",
        "hrdata",
    ):
        assert legacy not in port_decls, f"unexpected legacy port {legacy} in AXI RTL"


def test_axi4lite_rtl_structure_and_byte_lanes() -> None:
    mod = _access_kinds()
    text = generate_verilog(rtl_modules_for_emit(mod, "axi4-lite")[0])

    # Reset/idle and handshake contract.
    assert "assign awready = aresetn && !aw_pending && !bvalid_r;" in text
    assert "assign wready  = aresetn && !w_pending && !bvalid_r;" in text
    assert "assign arready     = aresetn && !rvalid_r;" in text
    assert "assign bresp  = 2'b00; // OKAY" in text
    assert "assign rresp       = 2'b00; // OKAY" in text
    assert "assign bvalid = bvalid_r;" in text
    assert "assign rvalid      = rvalid_r;" in text
    assert "assign aw_addr_aligned = aw_addr_sel & 12'hFFC;" in text
    assert "ar_addr_q <= araddr & 12'hFFC;" in text

    # AW/W independent capture + single write commit + WSTRB lanes.
    assert "assign aw_addr_sel     = aw_pending ? aw_addr_q : awaddr;" in text
    assert "assign w_data_sel      = w_pending ? w_data_q : wdata;" in text
    assert "assign w_strb_sel      = w_pending ? w_strb_q : wstrb;" in text
    assert "&& (aw_pending || aw_hs) && (w_pending || w_hs);" in text
    assert "assign reg_wr    = {4{wr_commit}} & w_strb_sel;" in text
    assert "assign reg_wdata = w_data_sel;" in text
    assert "if (wr_commit) begin" in text

    # Separate read/write hits support simultaneous independent channels.
    assert "assign ctrl_sel_wr   = reg_cs && (reg_addr == 12'h000);" in text
    assert "assign ctrl_sel_rd   = reg_rd && (reg_rd_addr == 12'h000);" in text
    assert "assign ctrl_sel      = ctrl_sel_wr | ctrl_sel_rd;" in text
    assert "assign wt_sel        = wt_sel_wr | wt_sel_rd;" in text
    assert "assign wt_wen        = wt_sel_wr && (|reg_wr);" in text
    assert "assign wt_data_wrdata = wt_wen ? reg_wdata[7:0] : 8'b0;" in text
    assert "assign reg_rd      = rvalid_r;" in text
    assert "assign reg_rd_addr = ar_addr_q;" in text

    # Read mux still includes all seven access types / last field for reads.
    for expr in ("ctrl_en", "irq_sticky", "irq_flag", "status_busy", "wt_data"):
        assert expr in text
    assert "pulse_sel_rd" in text


def test_axi4lite_direct_module_generation_and_c_header_branch() -> None:
    mod = Module(
        name="AxiDemo",
        bus=BusType.AXI4LITE,
        addr_width=12,
        registers=[
            Register(
                name="CTRL",
                base_addr=0,
                offset=0,
                fields=[
                    _field("STAT", 8, 8, AccessType.EXT_STATUS),
                    _field("GO", 4, 4, AccessType.RF_PULSE),
                    _field("EN", 0, 0, AccessType.RF_RW),
                ],
            ),
            Register(
                name="DATA",
                base_addr=0,
                offset=4,
                fields=[_field("VALUE", 7, 0, AccessType.EXT_WT)],
            ),
        ],
    )
    verilog = generate_verilog(mod)
    assert "module axidemo_axi4lite_rf" in verilog
    assert "module axidemo_apb_rf" not in verilog
    assert "module axidemo_ahb_rf" not in verilog
    assert "assign data_value_wrdata = data_wen ? reg_wdata[7:0] : 8'b0;" in verilog
    assert "assign data_wen" in verilog
    assert "data_sel_wr" in verilog and "data_sel_rd" in verilog

    header = generate_c_header(mod)
    assert "bus: axi4lite" in header
    assert "AXI4-Lite: 32-bit word-aligned decode" in header
    assert "WSTRB byte lanes" in header


def test_ral_package_has_fixed_three_bus_adapters_and_golden() -> None:
    mod = _access_kinds()
    text = generate_ral(mod)
    assert RAL_GOLDEN.is_file(), f"missing golden: {RAL_GOLDEN}"
    assert text == RAL_GOLDEN.read_text(encoding="utf-8")

    assert "APB, AHB-Lite and AXI4-Lite adapters included" in text
    assert "class access_kinds_axi4lite_bus_item extends uvm_sequence_item;" in text
    assert "class access_kinds_axi4lite_adapter extends uvm_reg_adapter;" in text
    assert text.count("supports_byte_enable = 0;") == 3
    assert text.count("provides_responses   = 0;") == 3
    assert text.count("item.strb  = (rw.kind == UVM_WRITE) ? 4'hF : 4'h0;") == 2
    assert "AXI4-Lite WSTRB: 4'hF word write, 4'h0 read" in text

    # RAL is bus-independent: AXI module still gets the same three adapters.
    axi_mod = load_module(EXAMPLES / "access_kinds.ir.json", bus="axi4-lite")
    axi_ral = generate_ral(axi_mod)
    assert "Bus: axi4lite" in axi_ral
    assert "class access_kinds_axi4lite_adapter extends uvm_reg_adapter;" in axi_ral
    assert "class access_kinds_apb_adapter extends uvm_reg_adapter;" in axi_ral
    assert "class access_kinds_ahb_adapter extends uvm_reg_adapter;" in axi_ral


def test_cli_bus_aliases_emit_only_axi4lite(tmp_path: Path) -> None:
    ir = EXAMPLES / "access_kinds.ir.json"
    if not ir.is_file():
        pytest.skip("examples missing")
    mod = load_module(ir)
    expected = generate_verilog(rtl_modules_for_emit(mod, "axi4-lite")[0])

    for alias in ("axi4-lite", "axi4lite", "axil", "axi4_lite"):
        out = tmp_path / alias.replace("-", "_")
        _run_cli(
            [
                "generate",
                str(ir),
                "--out",
                str(out),
                "--emit",
                "rtl",
                "--bus",
                alias,
            ]
        )
        folder = out / "access_kinds"
        names = sorted(p.name for p in folder.iterdir())
        assert names == ["access_kinds_axi4lite_rf.v"], (alias, names)
        assert (folder / "access_kinds_axi4lite_rf.v").read_text(
            encoding="utf-8"
        ) == expected


def test_cli_default_rtl_output_unchanged(tmp_path: Path) -> None:
    ir = EXAMPLES / "access_kinds.ir.json"
    if not ir.is_file():
        pytest.skip("examples missing")
    out = tmp_path / "out"
    _run_cli(["generate", str(ir), "--out", str(out), "--emit", "rtl"])
    names = sorted(p.name for p in (out / "access_kinds").iterdir())
    assert names == ["access_kinds_ahb_rf.v", "access_kinds_apb_rf.v"]
    assert not any("axi" in n for n in names)


def test_cli_check_axi4lite_golden() -> None:
    ir = EXAMPLES / "access_kinds.ir.json"
    if not ir.is_file() or not AXI_GOLDEN.is_file():
        pytest.skip("examples/golden missing")
    _run_cli(
        [
            "check",
            str(ir),
            "--bus",
            "axi4-lite",
            "--emit",
            "rtl",
            "--golden",
            str(GOLDEN),
        ]
    )


def test_cli_load_json_bus_alias_override(tmp_path: Path) -> None:
    ir = EXAMPLES / "access_kinds.ir.json"
    if not ir.is_file():
        pytest.skip("examples missing")
    out = tmp_path / "out"
    _run_cli(
        [
            "generate",
            str(ir),
            "--bus",
            "axil",
            "--out",
            str(out),
            "--emit",
            "rtl,ral",
        ]
    )
    folder = out / "access_kinds"
    assert sorted(p.name for p in folder.iterdir()) == [
        "access_kinds_axi4lite_rf.v",
        "access_kinds_ral_pkg.sv",
    ]
    assert load_module(ir, bus="axi4-lite").bus is BusType.AXI4LITE


def test_axi4lite_rendered_port_columns_aligned() -> None:
    mod = _access_kinds()
    text = generate_verilog(rtl_modules_for_emit(mod, "axi4-lite")[0])
    port_section = text.split("\n);", 1)[0]
    names = []
    for line in port_section.splitlines():
        stripped = line.strip()
        if stripped.startswith(("input ", "output ")):
            body = stripped.split("//")[0].rstrip().rstrip(",")
            names.append((line, body.split()[-1]))
    cols = {line.index(name) for line, name in names}
    assert len(cols) == 1, f"port names not column-aligned: {cols}"
    assert "\t" not in text
    assert not text.endswith("\n\n")
    assert all(line == line.rstrip() for line in text.splitlines())
