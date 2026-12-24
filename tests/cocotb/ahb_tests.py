"""cocotb smoke tests for generated AHB-Lite register-file RTL (access_kinds)."""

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

HSIZE_BYTE = 0
HSIZE_HALF = 1
HSIZE_WORD = 2
HTRANS_IDLE = 0b00
HTRANS_NONSEQ = 0b10


async def _reset_ahb(dut) -> None:
    dut.hrstn.value = 0
    dut.hsel.value = 0
    dut.haddr.value = 0
    dut.hwdata.value = 0
    dut.hburst.value = 0
    dut.hsize.value = HSIZE_WORD
    dut.htrans.value = HTRANS_IDLE
    dut.hwrite.value = 0
    dut.hreadyin.value = 1
    dut.irq_sticky_set.value = 0
    dut.status_busy.value = 0
    dut.wt_data.value = 0
    cocotb.start_soon(Clock(dut.hclk, 10, unit="ns").start())
    await Timer(25, unit="ns")
    await FallingEdge(dut.hclk)
    dut.hrstn.value = 1
    await RisingEdge(dut.hclk)
    await Timer(1, unit="ns")


def _drive_address_phase(
    dut,
    addr: int,
    *,
    write: bool,
    size: int,
    hsel: int = 1,
    htrans: int = HTRANS_NONSEQ,
    hreadyin: int = 1,
) -> None:
    dut.hsel.value = hsel
    dut.htrans.value = htrans
    dut.haddr.value = addr
    dut.hwrite.value = 1 if write else 0
    dut.hsize.value = size
    dut.hburst.value = 0
    dut.hreadyin.value = hreadyin


async def _ahb_write(dut, addr: int, data: int, size: int = HSIZE_WORD) -> None:
    await FallingEdge(dut.hclk)
    _drive_address_phase(dut, addr, write=True, size=size)
    await RisingEdge(dut.hclk)  # address phase sampled
    await Timer(1, unit="ns")
    assert int(dut.hreadyout.value) == 1
    assert int(dut.hresp.value) == 0
    await FallingEdge(dut.hclk)
    # Data phase: end address phase, present HWDATA.
    dut.hsel.value = 0
    dut.htrans.value = HTRANS_IDLE
    dut.hwrite.value = 0
    dut.hwdata.value = data
    await Timer(1, unit="ns")
    assert int(dut.hreadyout.value) == 1
    assert int(dut.hresp.value) == 0
    await RisingEdge(dut.hclk)  # data phase ends: write commits
    await Timer(1, unit="ns")


async def _ahb_read(dut, addr: int, size: int = HSIZE_WORD) -> int:
    await FallingEdge(dut.hclk)
    _drive_address_phase(dut, addr, write=False, size=size)
    await RisingEdge(dut.hclk)  # address phase sampled
    await Timer(1, unit="ns")
    assert int(dut.hreadyout.value) == 1
    assert int(dut.hresp.value) == 0
    await FallingEdge(dut.hclk)
    # Data phase: HRDATA is valid now; sample before the closing edge.
    value = int(dut.hrdata.value)
    dut.hsel.value = 0
    dut.htrans.value = HTRANS_IDLE
    dut.hwrite.value = 0
    await RisingEdge(dut.hclk)
    await Timer(1, unit="ns")
    return value


async def _pulse_hw_set_sticky(dut) -> None:
    await FallingEdge(dut.hclk)
    dut.irq_sticky_set.value = 1
    await RisingEdge(dut.hclk)
    await Timer(1, unit="ns")
    await FallingEdge(dut.hclk)
    dut.irq_sticky_set.value = 0


@cocotb.test()
async def test_ahb_reset_defaults_ready_hresp_and_idle(dut) -> None:
    await _reset_ahb(dut)
    assert int(dut.hreadyout.value) == 1
    assert int(dut.hresp.value) == 0
    assert int(dut.ctrl_wo.value) == 0
    assert int(dut.ctrl_en.value) == 0
    assert int(dut.irq_sticky.value) == 0
    assert int(dut.irq_flag.value) == 0
    assert int(dut.pulse_go.value) == 0
    assert int(dut.wt_sel.value) == 0
    assert int(dut.wt_wen.value) == 0
    assert int(dut.wt_data_wrdata.value) == 0
    for addr in (ADDR_CTRL, ADDR_IRQ, ADDR_PULSE, ADDR_STATUS, ADDR_WT):
        assert await _ahb_read(dut, addr) == 0

    # IDLE transfer (HTRANS[1]=0) must not write even with HSEL and HWRITE high.
    await FallingEdge(dut.hclk)
    _drive_address_phase(
        dut, ADDR_CTRL, write=True, size=HSIZE_WORD, htrans=HTRANS_IDLE
    )
    dut.hwdata.value = 0xFFFFFFFF
    await RisingEdge(dut.hclk)
    await Timer(1, unit="ns")
    await FallingEdge(dut.hclk)
    dut.hsel.value = 0
    dut.htrans.value = HTRANS_IDLE
    dut.hwrite.value = 0
    await RisingEdge(dut.hclk)
    await Timer(1, unit="ns")
    assert int(dut.ctrl_wo.value) == 0
    assert int(dut.ctrl_en.value) == 0

    # HREADYIN low blocks the address phase; HREADYOUT/HRESP stay ready/OKAY.
    await FallingEdge(dut.hclk)
    _drive_address_phase(
        dut, ADDR_CTRL, write=True, size=HSIZE_WORD, hreadyin=0
    )
    await RisingEdge(dut.hclk)
    await Timer(1, unit="ns")
    assert int(dut.hreadyout.value) == 1
    assert int(dut.hresp.value) == 0
    await FallingEdge(dut.hclk)
    dut.hsel.value = 0
    dut.htrans.value = HTRANS_IDLE
    dut.hwrite.value = 0
    dut.hreadyin.value = 1
    dut.hwdata.value = 0xFFFFFFFF
    await RisingEdge(dut.hclk)
    await Timer(1, unit="ns")
    assert int(dut.ctrl_wo.value) == 0
    assert int(dut.ctrl_en.value) == 0

    # Normal word write works afterwards.
    await _ahb_write(dut, ADDR_CTRL, 0x00030001, size=HSIZE_WORD)
    assert int(dut.ctrl_wo.value) == 3
    assert int(dut.ctrl_en.value) == 1


@cocotb.test()
async def test_ahb_word_write_read_ext_fields_and_w1c(dut) -> None:
    await _reset_ahb(dut)
    await _ahb_write(dut, ADDR_CTRL, 0xFFFFFFFF, size=HSIZE_WORD)
    assert int(dut.ctrl_wo.value) == 3
    assert int(dut.ctrl_en.value) == 1
    assert await _ahb_read(dut, ADDR_CTRL) == 0x00000001

    # PULSE: write 1 produces one-cycle pulse_go; read returns 0.
    await _ahb_write(dut, ADDR_PULSE, 0x00000001, size=HSIZE_WORD)
    assert int(dut.pulse_go.value) == 1
    await RisingEdge(dut.hclk)
    await Timer(1, unit="ns")
    assert int(dut.pulse_go.value) == 0
    assert await _ahb_read(dut, ADDR_PULSE) == 0

    # EXT_STATUS: read external input; software writes ignored.
    dut.status_busy.value = 1
    await Timer(1, unit="ns")
    assert await _ahb_read(dut, ADDR_STATUS) == 0x00000001
    await _ahb_write(dut, ADDR_STATUS, 0x00000000, size=HSIZE_WORD)
    assert await _ahb_read(dut, ADDR_STATUS) == 0x00000001
    dut.status_busy.value = 0
    assert await _ahb_read(dut, ADDR_STATUS) == 0

    # EXT_WT: read external fabric value; writing does not store data in RF.
    dut.wt_data.value = 0xA5
    await Timer(1, unit="ns")
    assert await _ahb_read(dut, ADDR_WT) == 0x000000A5
    await _ahb_write(dut, ADDR_WT, 0x0000005A, size=HSIZE_BYTE)
    assert await _ahb_read(dut, ADDR_WT) == 0x000000A5

    # RF_STICKY STICKY (bit 8): HW set, then byte write lane 1 at address 0x005 clears.
    await _pulse_hw_set_sticky(dut)
    assert int(dut.irq_sticky.value) == 1
    assert await _ahb_read(dut, ADDR_IRQ) == 0x00000100
    await _ahb_write(dut, ADDR_IRQ + 1, 0x00000100, size=HSIZE_BYTE)
    assert int(dut.irq_sticky.value) == 0
    assert await _ahb_read(dut, ADDR_IRQ) == 0


@cocotb.test()
async def test_ahb_hsize_byte_and_halfword_lanes(dut) -> None:
    await _reset_ahb(dut)
    # Word write: both byte lane 2 (WO [17:16]) and lane 0 (EN [0]) update.
    await _ahb_write(dut, ADDR_CTRL, 0x00030001, size=HSIZE_WORD)
    assert int(dut.ctrl_wo.value) == 3
    assert int(dut.ctrl_en.value) == 1

    # Byte write (HSIZE=0) at aligned address 0x000: only lane 0 -> clears EN.
    await _ahb_write(dut, ADDR_CTRL, 0x00000000, size=HSIZE_BYTE)
    assert int(dut.ctrl_wo.value) == 3
    assert int(dut.ctrl_en.value) == 0

    # Byte write at aligned address 0x000: sets EN again; WO untouched.
    await _ahb_write(dut, ADDR_CTRL, 0x00000001, size=HSIZE_BYTE)
    assert int(dut.ctrl_wo.value) == 3
    assert int(dut.ctrl_en.value) == 1

    # Byte write (HSIZE=0) to lane 2 at byte address 0x002: WO <- 2, EN unchanged.
    await _ahb_write(dut, 0x002, 0x00020000, size=HSIZE_BYTE)
    assert int(dut.ctrl_wo.value) == 2
    assert int(dut.ctrl_en.value) == 1

    # Halfword write (HSIZE=1) to upper half at byte address 0x002: WO <- 1, EN unchanged.
    await _ahb_write(dut, 0x002, 0x00010000, size=HSIZE_HALF)
    assert int(dut.ctrl_wo.value) == 1
    assert int(dut.ctrl_en.value) == 1

    # Byte write to lane 3 at byte address 0x003 only touches reserved bits.
    await _ahb_write(dut, 0x003, 0xFF000000, size=HSIZE_BYTE)
    assert int(dut.ctrl_wo.value) == 1
    assert int(dut.ctrl_en.value) == 1
    assert await _ahb_read(dut, ADDR_CTRL) == 0x00000001
