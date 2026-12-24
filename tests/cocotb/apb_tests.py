"""cocotb smoke tests for generated APB register-file RTL (access_kinds)."""

from __future__ import annotations

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

# RTL decodes the low AW+1 (=12) address bits: BaseAddr 0x10000 -> 0x000.
ADDR_CTRL = 0x000
ADDR_IRQ = 0x004
ADDR_PULSE = 0x008
ADDR_STATUS = 0x00C
ADDR_WT = 0x010


async def _reset_apb(dut) -> None:
    dut.prstn.value = 0
    dut.psel.value = 0
    dut.penable.value = 0
    dut.pwrite.value = 0
    dut.paddr.value = 0
    dut.pwdata.value = 0
    dut.pstrb.value = 0
    dut.irq_sticky_set.value = 0
    dut.status_busy.value = 0
    dut.wt_data.value = 0
    cocotb.start_soon(Clock(dut.pclk, 10, unit="ns").start())
    await Timer(25, unit="ns")
    await FallingEdge(dut.pclk)
    dut.prstn.value = 1
    await RisingEdge(dut.pclk)
    await Timer(1, unit="ns")


async def _apb_write(dut, addr: int, data: int, strb: int = 0xF) -> None:
    await FallingEdge(dut.pclk)
    dut.psel.value = 1
    dut.penable.value = 0
    dut.pwrite.value = 1
    dut.paddr.value = addr
    dut.pwdata.value = data
    dut.pstrb.value = strb
    await RisingEdge(dut.pclk)
    await FallingEdge(dut.pclk)
    dut.penable.value = 1
    await Timer(1, unit="ns")
    assert int(dut.pready.value) == 1
    assert int(dut.pslverr.value) == 0
    await RisingEdge(dut.pclk)
    await Timer(1, unit="ns")
    dut.psel.value = 0
    dut.penable.value = 0
    dut.pwrite.value = 0
    dut.pstrb.value = 0


async def _apb_read(dut, addr: int) -> int:
    await FallingEdge(dut.pclk)
    dut.psel.value = 1
    dut.penable.value = 0
    dut.pwrite.value = 0
    dut.paddr.value = addr
    dut.pwdata.value = 0
    dut.pstrb.value = 0
    await RisingEdge(dut.pclk)
    await FallingEdge(dut.pclk)
    dut.penable.value = 1
    await Timer(1, unit="ns")
    assert int(dut.pready.value) == 1
    assert int(dut.pslverr.value) == 0
    value = int(dut.prdata.value)
    await RisingEdge(dut.pclk)
    await Timer(1, unit="ns")
    dut.psel.value = 0
    dut.penable.value = 0
    dut.paddr.value = 0
    return value


@cocotb.test()
async def test_apb_reset_defaults_and_bus_outputs(dut) -> None:
    await _reset_apb(dut)
    assert int(dut.pready.value) == 1
    assert int(dut.pslverr.value) == 0
    assert int(dut.ctrl_wo.value) == 0
    assert int(dut.ctrl_en.value) == 0
    assert int(dut.irq_sticky.value) == 0
    assert int(dut.irq_flag.value) == 0
    assert int(dut.pulse_go.value) == 0
    assert int(dut.wt_sel.value) == 0
    assert int(dut.wt_wen.value) == 0
    assert int(dut.wt_data_wrdata.value) == 0
    for addr in (ADDR_CTRL, ADDR_IRQ, ADDR_PULSE, ADDR_STATUS, ADDR_WT):
        assert await _apb_read(dut, addr) == 0


@cocotb.test()
async def test_apb_rw_wo_reserved_and_pstrb(dut) -> None:
    await _reset_apb(dut)

    # CTRL: WO [17:16] = RF_WO, EN [0] = RF_RW. All reserved bits written 1.
    await _apb_write(dut, ADDR_CTRL, 0xFFFFFFFF, 0xF)
    assert int(dut.ctrl_wo.value) == 0b11
    assert int(dut.ctrl_en.value) == 1
    # Readback sees only RW EN; WO and reserved bits read as 0.
    assert await _apb_read(dut, ADDR_CTRL) == 0x00000001

    # PSTRB byte 0 only: EN clears, WO byte lane 2 is not written.
    await _apb_write(dut, ADDR_CTRL, 0x00020000, 0b0001)
    assert int(dut.ctrl_wo.value) == 0b11
    assert int(dut.ctrl_en.value) == 0
    assert await _apb_read(dut, ADDR_CTRL) == 0

    # PSTRB byte 2 only: WO changes to 01, EN byte lane 0 is not written.
    await _apb_write(dut, ADDR_CTRL, 0x00010001, 0b0100)
    assert int(dut.ctrl_wo.value) == 0b01
    assert int(dut.ctrl_en.value) == 0
    assert await _apb_read(dut, ADDR_CTRL) == 0

    # PSTRB byte 0 sets EN again.
    await _apb_write(dut, ADDR_CTRL, 0x00000001, 0b0001)
    assert int(dut.ctrl_en.value) == 1
    assert await _apb_read(dut, ADDR_CTRL) == 0x00000001


@cocotb.test()
async def test_apb_w1c_sticky_and_hw_priority(dut) -> None:
    await _reset_apb(dut)

    # RF_W1C FLAG has no hardware set in this IR: writing 1/0 keeps it 0.
    await _apb_write(dut, ADDR_IRQ, 0x00000001, 0b0001)
    assert await _apb_read(dut, ADDR_IRQ) == 0

    # RF_STICKY STICKY (bit 8) is set by the hardware input.
    await FallingEdge(dut.pclk)
    dut.irq_sticky_set.value = 1
    await RisingEdge(dut.pclk)
    await Timer(1, unit="ns")
    assert int(dut.irq_sticky.value) == 1
    await FallingEdge(dut.pclk)
    dut.irq_sticky_set.value = 0
    assert await _apb_read(dut, ADDR_IRQ) == 0x00000100

    # Software W1C clear via byte lane 1 (pstrb[1]).
    await _apb_write(dut, ADDR_IRQ, 0x00000100, 0b0010)
    assert int(dut.irq_sticky.value) == 0
    assert await _apb_read(dut, ADDR_IRQ) == 0

    # Same-cycle hardware set wins over software clear: (q & ~clr) | set.
    await FallingEdge(dut.pclk)
    dut.irq_sticky_set.value = 1
    await RisingEdge(dut.pclk)
    await Timer(1, unit="ns")
    await FallingEdge(dut.pclk)
    dut.irq_sticky_set.value = 0
    assert int(dut.irq_sticky.value) == 1

    await FallingEdge(dut.pclk)
    dut.psel.value = 1
    dut.penable.value = 0
    dut.pwrite.value = 1
    dut.paddr.value = ADDR_IRQ
    dut.pwdata.value = 0x00000100
    dut.pstrb.value = 0b0010
    await RisingEdge(dut.pclk)
    await FallingEdge(dut.pclk)
    dut.penable.value = 1
    dut.irq_sticky_set.value = 1  # asserted on the same edge as the SW clear
    await RisingEdge(dut.pclk)
    await Timer(1, unit="ns")
    assert int(dut.irq_sticky.value) == 1
    dut.psel.value = 0
    dut.penable.value = 0
    dut.pwrite.value = 0
    dut.pstrb.value = 0
    dut.irq_sticky_set.value = 0
    assert await _apb_read(dut, ADDR_IRQ) == 0x00000100

    # With hardware set deasserted, software W1C clears it again.
    await _apb_write(dut, ADDR_IRQ, 0x00000100, 0b0010)
    assert await _apb_read(dut, ADDR_IRQ) == 0


@cocotb.test()
async def test_apb_pulse_single_cycle_and_read_zero(dut) -> None:
    await _reset_apb(dut)
    assert int(dut.pulse_go.value) == 0

    await _apb_write(dut, ADDR_PULSE, 0x00000001)
    # pulse_go is high right after the access edge, then clears on the next edge.
    assert int(dut.pulse_go.value) == 1
    await RisingEdge(dut.pclk)
    await Timer(1, unit="ns")
    assert int(dut.pulse_go.value) == 0
    assert await _apb_read(dut, ADDR_PULSE) == 0

    # Writing 0 or only reserved bits must not pulse.
    await _apb_write(dut, ADDR_PULSE, 0x00000000)
    assert int(dut.pulse_go.value) == 0
    await _apb_write(dut, ADDR_PULSE, 0xFFFFFFFE)
    assert int(dut.pulse_go.value) == 0
    assert await _apb_read(dut, ADDR_PULSE) == 0


@cocotb.test()
async def test_apb_ext_status_and_write_through(dut) -> None:
    await _reset_apb(dut)

    # EXT_STATUS: reads external input; software writes are ignored.
    dut.status_busy.value = 1
    await Timer(1, unit="ns")
    assert await _apb_read(dut, ADDR_STATUS) == 0x00000001
    await _apb_write(dut, ADDR_STATUS, 0x00000000)
    await _apb_write(dut, ADDR_STATUS, 0xFFFFFFFF)
    assert await _apb_read(dut, ADDR_STATUS) == 0x00000001
    dut.status_busy.value = 0
    assert await _apb_read(dut, ADDR_STATUS) == 0

    # EXT_WT: read returns external fabric value.
    dut.wt_data.value = 0xA5
    await Timer(1, unit="ns")
    assert await _apb_read(dut, ADDR_WT) == 0x000000A5

    # EXT_WT write: wt_sel may assert in SETUP, wt_wen/wt_data_wrdata only in ACCESS.
    await FallingEdge(dut.pclk)
    dut.psel.value = 1
    dut.penable.value = 0
    dut.pwrite.value = 1
    dut.paddr.value = ADDR_WT
    dut.pwdata.value = 0x0000005A
    dut.pstrb.value = 0b0001
    await Timer(1, unit="ns")
    assert int(dut.wt_sel.value) == 1
    assert int(dut.wt_wen.value) == 0
    assert int(dut.wt_data_wrdata.value) == 0
    await RisingEdge(dut.pclk)
    await FallingEdge(dut.pclk)
    dut.penable.value = 1
    await Timer(1, unit="ns")
    assert int(dut.wt_sel.value) == 1
    assert int(dut.wt_wen.value) == 1
    assert int(dut.wt_data_wrdata.value) == 0x5A
    await RisingEdge(dut.pclk)
    await Timer(1, unit="ns")
    dut.psel.value = 0
    dut.penable.value = 0
    dut.pwrite.value = 0
    dut.pstrb.value = 0
    await Timer(1, unit="ns")
    assert int(dut.wt_sel.value) == 0
    assert int(dut.wt_wen.value) == 0
    assert int(dut.wt_data_wrdata.value) == 0

    # Write-through data is not stored in the RF; readback stays external.
    assert await _apb_read(dut, ADDR_WT) == 0x000000A5
