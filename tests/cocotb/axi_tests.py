"""cocotb smoke tests for generated AXI4-Lite register-file RTL (access_kinds)."""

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


async def _reset_axi(dut) -> None:
    dut.aresetn.value = 0
    dut.awaddr.value = 0
    dut.awvalid.value = 0
    dut.wdata.value = 0
    dut.wstrb.value = 0
    dut.wvalid.value = 0
    dut.bready.value = 0
    dut.araddr.value = 0
    dut.arvalid.value = 0
    dut.rready.value = 0
    dut.irq_sticky_set.value = 0
    dut.status_busy.value = 0
    dut.wt_data.value = 0
    cocotb.start_soon(Clock(dut.aclk, 10, unit="ns").start())
    await Timer(25, unit="ns")
    await FallingEdge(dut.aclk)
    dut.aresetn.value = 1
    await RisingEdge(dut.aclk)
    await FallingEdge(dut.aclk)
    await Timer(1, unit="ns")


async def _send_aw(dut, addr: int) -> None:
    """Complete one AW handshake and return on the following falling edge."""
    await FallingEdge(dut.aclk)
    dut.awaddr.value = addr
    dut.awvalid.value = 1
    await Timer(1, unit="ns")
    assert int(dut.awready.value) == 1, "AWREADY expected high"
    await RisingEdge(dut.aclk)  # AW handshake
    await FallingEdge(dut.aclk)
    dut.awvalid.value = 0
    await Timer(1, unit="ns")


async def _send_w(dut, data: int, strb: int = 0xF) -> None:
    """Complete one W handshake and return on the following falling edge."""
    await FallingEdge(dut.aclk)
    dut.wdata.value = data
    dut.wstrb.value = strb
    dut.wvalid.value = 1
    await Timer(1, unit="ns")
    assert int(dut.wready.value) == 1, "WREADY expected high"
    await RisingEdge(dut.aclk)  # W handshake (commit if AW already held)
    await FallingEdge(dut.aclk)
    dut.wvalid.value = 0
    await Timer(1, unit="ns")


async def _send_aw_w(dut, addr: int, data: int, strb: int = 0xF) -> None:
    """Present AW and W together; both must handshake on the same edge."""
    await FallingEdge(dut.aclk)
    dut.awaddr.value = addr
    dut.awvalid.value = 1
    dut.wdata.value = data
    dut.wstrb.value = strb
    dut.wvalid.value = 1
    await Timer(1, unit="ns")
    assert int(dut.awready.value) == 1, "AWREADY expected high"
    assert int(dut.wready.value) == 1, "WREADY expected high"
    await RisingEdge(dut.aclk)  # both handshakes + write commit
    await FallingEdge(dut.aclk)
    dut.awvalid.value = 0
    dut.wvalid.value = 0
    await Timer(1, unit="ns")


async def _complete_b(dut, *, ready_delay: int = 0) -> None:
    """Finish the current B response, optionally holding BREADY low first."""
    for _ in range(ready_delay):
        assert int(dut.bvalid.value) == 1, "BVALID must hold while BREADY=0"
        assert int(dut.bresp.value) == 0
        await RisingEdge(dut.aclk)
        await FallingEdge(dut.aclk)
        await Timer(1, unit="ns")
    assert int(dut.bvalid.value) == 1, "BVALID expected high"
    assert int(dut.bresp.value) == 0, "BRESP expected OKAY"
    dut.bready.value = 1
    await Timer(1, unit="ns")
    assert int(dut.bvalid.value) == 1
    await RisingEdge(dut.aclk)  # B handshake
    await FallingEdge(dut.aclk)
    dut.bready.value = 0
    await Timer(1, unit="ns")
    assert int(dut.bvalid.value) == 0, "BVALID must drop after B handshake"


async def _write(
    dut,
    addr: int,
    data: int,
    strb: int = 0xF,
    *,
    order: str = "simul",
    bready_delay: int = 0,
) -> None:
    if order == "simul":
        await _send_aw_w(dut, addr, data, strb)
    elif order == "aw_first":
        await _send_aw(dut, addr)
        assert int(dut.bvalid.value) == 0, "write must not commit before W"
        assert int(dut.awready.value) == 0, "AWREADY low while AW is held"
        assert int(dut.wready.value) == 1, "WREADY still high waiting for W"
        await _send_w(dut, data, strb)
    elif order == "w_first":
        await _send_w(dut, data, strb)
        assert int(dut.bvalid.value) == 0, "write must not commit before AW"
        assert int(dut.wready.value) == 0, "WREADY low while W is held"
        assert int(dut.awready.value) == 1, "AWREADY still high waiting for AW"
        await _send_aw(dut, addr)
    else:
        raise ValueError(order)
    assert int(dut.bvalid.value) == 1, "BVALID must rise next cycle after commit"
    await _complete_b(dut, ready_delay=bready_delay)


async def _read(dut, addr: int, *, rready_delay: int = 0) -> int:
    await FallingEdge(dut.aclk)
    dut.araddr.value = addr
    dut.arvalid.value = 1
    await Timer(1, unit="ns")
    assert int(dut.arready.value) == 1, "ARREADY expected high when idle"
    await RisingEdge(dut.aclk)  # AR handshake
    await FallingEdge(dut.aclk)
    dut.arvalid.value = 0
    await Timer(1, unit="ns")
    assert int(dut.rvalid.value) == 1, "RVALID must rise cycle after AR"
    assert int(dut.rresp.value) == 0, "RRESP expected OKAY"
    assert int(dut.arready.value) == 0, "ARREADY must be low while RVALID=1"
    value = int(dut.rdata.value)
    for _ in range(rready_delay):
        assert int(dut.rvalid.value) == 1, "RVALID must hold while RREADY=0"
        assert int(dut.rdata.value) == value, "RDATA must stay stable"
        assert int(dut.arready.value) == 0
        await RisingEdge(dut.aclk)
        await FallingEdge(dut.aclk)
        await Timer(1, unit="ns")
    assert int(dut.rvalid.value) == 1
    assert int(dut.rdata.value) == value
    dut.rready.value = 1
    await Timer(1, unit="ns")
    assert int(dut.rvalid.value) == 1
    await RisingEdge(dut.aclk)  # R handshake
    await FallingEdge(dut.aclk)
    dut.rready.value = 0
    await Timer(1, unit="ns")
    assert int(dut.rvalid.value) == 0, "RVALID must drop after R handshake"
    assert int(dut.arready.value) == 1, "ARREADY returns high once idle"
    return value


async def _pulse_hw_set_sticky(dut) -> None:
    await FallingEdge(dut.aclk)
    dut.irq_sticky_set.value = 1
    await RisingEdge(dut.aclk)
    await FallingEdge(dut.aclk)
    dut.irq_sticky_set.value = 0
    await Timer(1, unit="ns")


@cocotb.test()
async def test_axi4lite_reset_idle_and_reserved_addrs(dut) -> None:
    await _reset_axi(dut)
    assert int(dut.bvalid.value) == 0
    assert int(dut.rvalid.value) == 0
    assert int(dut.bresp.value) == 0
    assert int(dut.rresp.value) == 0
    assert int(dut.awready.value) == 1
    assert int(dut.wready.value) == 1
    assert int(dut.arready.value) == 1
    assert int(dut.rdata.value) == 0
    assert int(dut.ctrl_wo.value) == 0
    assert int(dut.ctrl_en.value) == 0
    assert int(dut.irq_sticky.value) == 0
    assert int(dut.irq_flag.value) == 0
    assert int(dut.pulse_go.value) == 0
    assert int(dut.wt_sel.value) == 0
    assert int(dut.wt_wen.value) == 0
    assert int(dut.wt_data_wrdata.value) == 0

    for addr in (ADDR_CTRL, ADDR_IRQ, ADDR_PULSE, ADDR_STATUS, ADDR_WT):
        assert await _read(dut, addr) == 0

    # Reserved addresses read as zero and ignore writes.
    assert await _read(dut, 0x014) == 0
    assert await _read(dut, 0x0FC) == 0
    await _write(dut, 0x014, 0xFFFFFFFF, 0xF)
    await _write(dut, 0x020, 0xFFFFFFFF, 0xF)
    await _write(dut, 0x0FC, 0xFFFFFFFF, 0xF)
    assert int(dut.ctrl_wo.value) == 0
    assert int(dut.ctrl_en.value) == 0
    assert int(dut.irq_sticky.value) == 0
    assert int(dut.irq_flag.value) == 0
    assert int(dut.pulse_go.value) == 0
    assert int(dut.wt_sel.value) == 0
    assert int(dut.wt_wen.value) == 0
    assert int(dut.wt_data_wrdata.value) == 0
    assert await _read(dut, 0x014) == 0
    assert await _read(dut, 0x020) == 0
    assert await _read(dut, 0x0FC) == 0


@cocotb.test()
async def test_axi4lite_word_rw_and_aw_w_order(dut) -> None:
    await _reset_axi(dut)

    # Simultaneous AW/W arrival: commit once, BVALID next cycle.
    await _write(dut, ADDR_CTRL, 0xFFFFFFFF, 0xF, order="simul")
    assert int(dut.ctrl_wo.value) == 0b11
    assert int(dut.ctrl_en.value) == 1
    # Readback: RW EN only; WO writes are stored to logic output but read 0.
    assert await _read(dut, ADDR_CTRL) == 0x00000001

    # AW arrives first; W later. AW is latched and only committed once W arrives.
    await _write(dut, ADDR_CTRL, 0x00020000, 0xF, order="aw_first")
    assert int(dut.ctrl_wo.value) == 0b10
    assert int(dut.ctrl_en.value) == 0
    assert await _read(dut, ADDR_CTRL) == 0

    # W arrives first; AW later. W data/strb are latched until AW arrives.
    await _write(dut, ADDR_CTRL, 0x00030001, 0xF, order="w_first")
    assert int(dut.ctrl_wo.value) == 0b11
    assert int(dut.ctrl_en.value) == 1
    assert await _read(dut, ADDR_CTRL) == 0x00000001

    # Both orders with BREADY backpressure do not duplicate the write.
    await _write(dut, ADDR_CTRL, 0x00010000, 0xF, order="aw_first", bready_delay=3)
    assert int(dut.ctrl_wo.value) == 0b01
    assert int(dut.ctrl_en.value) == 0
    await _write(dut, ADDR_CTRL, 0x00020001, 0xF, order="w_first", bready_delay=2)
    assert int(dut.ctrl_wo.value) == 0b10
    assert int(dut.ctrl_en.value) == 1
    assert await _read(dut, ADDR_CTRL) == 0x00000001


@cocotb.test()
async def test_axi4lite_wstrb_byte_lanes(dut) -> None:
    await _reset_axi(dut)
    # Seed CTRL with WO=3 (byte lane 2) and EN=1 (byte lane 0).
    await _write(dut, ADDR_CTRL, 0x00030001, 0xF)
    assert int(dut.ctrl_wo.value) == 3
    assert int(dut.ctrl_en.value) == 1

    # Lane 0 only: bit0=1 keeps EN set and never touches WO (upper data bits
    # in the same write are ignored because only byte lane 0 is enabled).
    await _write(dut, ADDR_CTRL, 0xFFFFFFFF, 0b0001)
    assert int(dut.ctrl_en.value) == 1
    assert int(dut.ctrl_wo.value) == 3
    await _write(dut, ADDR_CTRL, 0xFFFFFFFE, 0b0001)
    assert int(dut.ctrl_en.value) == 0
    assert int(dut.ctrl_wo.value) == 3

    # Lane 2 only: updates WO to 1, does not touch EN (kept 0 from above).
    await _write(dut, ADDR_CTRL, 0x00010001, 0b0100)
    assert int(dut.ctrl_wo.value) == 1
    assert int(dut.ctrl_en.value) == 0

    # Lane 0 only again: sets EN, does not touch WO.
    await _write(dut, ADDR_CTRL, 0x00000001, 0b0001)
    assert int(dut.ctrl_wo.value) == 1
    assert int(dut.ctrl_en.value) == 1

    # Lane 1 (reserved bits [15:8]) and lane 3 (reserved [31:24]) touch nothing.
    await _write(dut, ADDR_CTRL, 0xFFFFFFFF, 0b0010)
    assert int(dut.ctrl_wo.value) == 1
    assert int(dut.ctrl_en.value) == 1
    await _write(dut, ADDR_CTRL, 0xFFFFFFFF, 0b1000)
    assert int(dut.ctrl_wo.value) == 1
    assert int(dut.ctrl_en.value) == 1

    # WSTRB=0000 is a valid handshake but writes no byte lane.
    await _write(dut, ADDR_CTRL, 0x00020000, 0b0000)
    assert int(dut.ctrl_wo.value) == 1
    assert int(dut.ctrl_en.value) == 1

    # Lanes 0+1: EN cleared, WO untouched.
    await _write(dut, ADDR_CTRL, 0x00020000, 0b0011)
    assert int(dut.ctrl_wo.value) == 1
    assert int(dut.ctrl_en.value) == 0
    assert await _read(dut, ADDR_CTRL) == 0

    # All lanes: both fields update together.
    await _write(dut, ADDR_CTRL, 0x00030001, 0b1111)
    assert int(dut.ctrl_wo.value) == 3
    assert int(dut.ctrl_en.value) == 1
    assert await _read(dut, ADDR_CTRL) == 0x00000001


@cocotb.test()
async def test_axi4lite_address_word_alignment(dut) -> None:
    await _reset_axi(dut)

    # Byte addresses with low bits [1:0] != 0 still decode the word register.
    await _write(dut, ADDR_CTRL + 2, 0x00030001, 0xF)
    assert int(dut.ctrl_wo.value) == 3
    assert int(dut.ctrl_en.value) == 1
    for off in (1, 2, 3):
        assert await _read(dut, ADDR_CTRL + off) == 0x00000001

    # Byte-offset write with byte strobe targets the word-aligned register.
    await _write(dut, ADDR_CTRL + 3, 0x00010000, 0b0100)
    assert int(dut.ctrl_wo.value) == 1
    assert int(dut.ctrl_en.value) == 1

    # Reserved word with byte offsets: masked to 0x014 (unmapped) -> read 0/ignored.
    assert await _read(dut, 0x016) == 0
    await _write(dut, 0x017, 0xFFFFFFFF, 0xF)
    assert int(dut.ctrl_wo.value) == 1
    assert int(dut.ctrl_en.value) == 1
    assert await _read(dut, 0x014) == 0


@cocotb.test()
async def test_axi4lite_b_and_r_backpressure_no_new_requests(dut) -> None:
    await _reset_axi(dut)

    # Commit a write with BREADY=0: BVALID/BRESP must hold; AWREADY/WREADY=0.
    await _send_aw_w(dut, ADDR_CTRL, 0x00030001, 0xF)
    assert int(dut.bvalid.value) == 1
    assert int(dut.bresp.value) == 0
    assert int(dut.awready.value) == 0
    assert int(dut.wready.value) == 0
    assert int(dut.arready.value) == 1  # read channel still idle
    assert int(dut.ctrl_wo.value) == 3
    assert int(dut.ctrl_en.value) == 1

    # Try to queue a second write while BVALID=1; it must not be accepted.
    dut.awaddr.value = ADDR_CTRL
    dut.awvalid.value = 1
    dut.wdata.value = 0x00000000
    dut.wstrb.value = 0xF
    dut.wvalid.value = 1
    for _ in range(3):
        await Timer(1, unit="ns")
        assert int(dut.bvalid.value) == 1
        assert int(dut.bresp.value) == 0
        assert int(dut.awready.value) == 0
        assert int(dut.wready.value) == 0
        assert int(dut.ctrl_wo.value) == 3
        assert int(dut.ctrl_en.value) == 1
        await RisingEdge(dut.aclk)
        await FallingEdge(dut.aclk)
    dut.awvalid.value = 0
    dut.wvalid.value = 0
    await Timer(1, unit="ns")
    assert int(dut.bvalid.value) == 1
    assert int(dut.ctrl_wo.value) == 3
    assert int(dut.ctrl_en.value) == 1

    # Complete B; no extra write happened and ready returns next cycle.
    await _complete_b(dut)
    assert int(dut.awready.value) == 1
    assert int(dut.wready.value) == 1
    assert int(dut.ctrl_wo.value) == 3
    assert int(dut.ctrl_en.value) == 1
    assert int(dut.bvalid.value) == 0
    assert await _read(dut, ADDR_CTRL) == 0x00000001

    # RREADY backpressure: RVALID/RDATA/RRESP hold, ARREADY=0.
    assert await _read(dut, ADDR_CTRL, rready_delay=3) == 0x00000001

    # New AR presented while RVALID=1 must not be accepted.
    await FallingEdge(dut.aclk)
    dut.araddr.value = ADDR_CTRL
    dut.arvalid.value = 1
    await Timer(1, unit="ns")
    assert int(dut.arready.value) == 1
    await RisingEdge(dut.aclk)  # AR handshake
    await FallingEdge(dut.aclk)
    dut.arvalid.value = 0
    await Timer(1, unit="ns")
    assert int(dut.rvalid.value) == 1
    assert int(dut.rdata.value) == 0x00000001
    assert int(dut.rresp.value) == 0
    assert int(dut.arready.value) == 0
    dut.araddr.value = ADDR_IRQ
    dut.arvalid.value = 1
    for _ in range(2):
        await Timer(1, unit="ns")
        assert int(dut.arready.value) == 0
        assert int(dut.rvalid.value) == 1
        assert int(dut.rdata.value) == 0x00000001
        assert int(dut.rresp.value) == 0
        await RisingEdge(dut.aclk)
        await FallingEdge(dut.aclk)
    dut.arvalid.value = 0
    await Timer(1, unit="ns")
    assert int(dut.rvalid.value) == 1
    assert int(dut.rdata.value) == 0x00000001
    dut.rready.value = 1
    await Timer(1, unit="ns")
    await RisingEdge(dut.aclk)  # R handshake
    await FallingEdge(dut.aclk)
    dut.rready.value = 0
    await Timer(1, unit="ns")
    assert int(dut.rvalid.value) == 0
    assert int(dut.arready.value) == 1
    assert int(dut.rdata.value) == 0  # idle read mux returns 0

    # A subsequent read still works after the backpressure sequence.
    assert await _read(dut, ADDR_IRQ) == 0

    # Simultaneous read and write to different registers stay independent.
    await FallingEdge(dut.aclk)
    dut.araddr.value = ADDR_CTRL
    dut.arvalid.value = 1
    await Timer(1, unit="ns")
    await RisingEdge(dut.aclk)  # AR handshake; RVALID high next cycle
    await FallingEdge(dut.aclk)
    dut.arvalid.value = 0
    await Timer(1, unit="ns")
    assert int(dut.rvalid.value) == 1
    assert int(dut.rdata.value) == 0x00000001
    dut.awaddr.value = ADDR_IRQ
    dut.awvalid.value = 1
    dut.wdata.value = 0x00000100
    dut.wstrb.value = 0b0010
    dut.wvalid.value = 1
    await Timer(1, unit="ns")
    assert int(dut.awready.value) == 1
    assert int(dut.wready.value) == 1
    assert int(dut.rdata.value) == 0x00000001  # read data unaffected by write commit
    await RisingEdge(dut.aclk)  # write commit while R response still pending
    await FallingEdge(dut.aclk)
    dut.awvalid.value = 0
    dut.wvalid.value = 0
    await Timer(1, unit="ns")
    assert int(dut.bvalid.value) == 1
    assert int(dut.rvalid.value) == 1
    assert int(dut.rdata.value) == 0x00000001
    assert int(dut.irq_sticky.value) == 0  # clearing an already-zero sticky bit
    dut.rready.value = 1
    await Timer(1, unit="ns")
    await RisingEdge(dut.aclk)  # R handshake (B still held)
    await FallingEdge(dut.aclk)
    dut.rready.value = 0
    await Timer(1, unit="ns")
    assert int(dut.rvalid.value) == 0
    assert int(dut.bvalid.value) == 1
    await _complete_b(dut)
    assert await _read(dut, ADDR_CTRL) == 0x00000001


@cocotb.test()
async def test_axi4lite_seven_access_types(dut) -> None:
    await _reset_axi(dut)

    # RF_RW (CTRL.EN) and RF_WO (CTRL.WO).
    await _write(dut, ADDR_CTRL, 0x00030001, 0xF)
    assert int(dut.ctrl_wo.value) == 3
    assert int(dut.ctrl_en.value) == 1
    assert await _read(dut, ADDR_CTRL) == 0x00000001

    # RF_W1C FLAG (IRQ bit 0, no HW set input here): writing 1/0 keeps 0.
    await _write(dut, ADDR_IRQ, 0x00000001, 0xF)
    assert int(dut.irq_flag.value) == 0
    await _write(dut, ADDR_IRQ, 0x00000000, 0xF)
    assert int(dut.irq_flag.value) == 0
    assert await _read(dut, ADDR_IRQ) == 0

    # RF_PULSE GO: one-cycle pulse after commit, reads back 0.
    await _send_aw_w(dut, ADDR_PULSE, 0x00000001, 0xF)
    assert int(dut.bvalid.value) == 1
    assert int(dut.pulse_go.value) == 1
    await _complete_b(dut)
    assert int(dut.pulse_go.value) == 0
    assert await _read(dut, ADDR_PULSE) == 0

    # Writing 0 or only reserved bits must not pulse.
    await _send_aw_w(dut, ADDR_PULSE, 0x00000000, 0xF)
    assert int(dut.pulse_go.value) == 0
    await _complete_b(dut)
    await _send_aw_w(dut, ADDR_PULSE, 0xFFFFFFFE, 0xF)
    assert int(dut.pulse_go.value) == 0
    await _complete_b(dut)
    assert await _read(dut, ADDR_PULSE) == 0

    # RF_STICKY: HW set + SW W1C (byte lane 1), reads back bit 8.
    await _pulse_hw_set_sticky(dut)
    assert int(dut.irq_sticky.value) == 1
    assert await _read(dut, ADDR_IRQ) == 0x00000100

    # Writing lane 0 (FLAG) must not clear sticky in lane 1.
    await _write(dut, ADDR_IRQ, 0x00000000, 0b0001)
    assert int(dut.irq_sticky.value) == 1
    assert await _read(dut, ADDR_IRQ) == 0x00000100

    # W1C clear using only byte lane 1.
    await _write(dut, ADDR_IRQ, 0x00000100, 0b0010)
    assert int(dut.irq_sticky.value) == 0
    assert await _read(dut, ADDR_IRQ) == 0

    # Same-cycle HW set has priority over SW clear at the write commit edge.
    await FallingEdge(dut.aclk)
    dut.irq_sticky_set.value = 1
    dut.awaddr.value = ADDR_IRQ
    dut.awvalid.value = 1
    dut.wdata.value = 0x00000100
    dut.wstrb.value = 0b0010
    dut.wvalid.value = 1
    await Timer(1, unit="ns")
    assert int(dut.awready.value) == 1
    assert int(dut.wready.value) == 1
    await RisingEdge(dut.aclk)  # commit + hardware set same edge
    await FallingEdge(dut.aclk)
    dut.awvalid.value = 0
    dut.wvalid.value = 0
    dut.irq_sticky_set.value = 0
    await Timer(1, unit="ns")
    assert int(dut.bvalid.value) == 1
    assert int(dut.irq_sticky.value) == 1
    await _complete_b(dut)
    assert int(dut.irq_sticky.value) == 1
    assert await _read(dut, ADDR_IRQ) == 0x00000100

    # With hardware set deasserted, W1C clears sticky again.
    await _write(dut, ADDR_IRQ, 0x00000100, 0b0010)
    assert int(dut.irq_sticky.value) == 0
    assert await _read(dut, ADDR_IRQ) == 0

    # EXT_STATUS: read external input, software writes ignored.
    dut.status_busy.value = 1
    await Timer(1, unit="ns")
    assert await _read(dut, ADDR_STATUS) == 0x00000001
    await _write(dut, ADDR_STATUS, 0x00000000, 0xF)
    await _write(dut, ADDR_STATUS, 0xFFFFFFFF, 0xF)
    assert await _read(dut, ADDR_STATUS) == 0x00000001
    dut.status_busy.value = 0
    await Timer(1, unit="ns")
    assert await _read(dut, ADDR_STATUS) == 0

    # EXT_WT: read external fabric value; wt_sel asserts on read address hit.
    dut.wt_data.value = 0xA5
    await Timer(1, unit="ns")
    await FallingEdge(dut.aclk)
    dut.araddr.value = ADDR_WT
    dut.arvalid.value = 1
    await Timer(1, unit="ns")
    assert int(dut.arready.value) == 1
    await RisingEdge(dut.aclk)
    await FallingEdge(dut.aclk)
    dut.arvalid.value = 0
    await Timer(1, unit="ns")
    assert int(dut.rvalid.value) == 1
    assert int(dut.rdata.value) == 0x000000A5
    assert int(dut.rresp.value) == 0
    assert int(dut.wt_sel.value) == 1  # read address hit
    assert int(dut.wt_wen.value) == 0
    assert int(dut.wt_data_wrdata.value) == 0
    dut.rready.value = 1
    await Timer(1, unit="ns")
    await RisingEdge(dut.aclk)
    await FallingEdge(dut.aclk)
    dut.rready.value = 0
    await Timer(1, unit="ns")
    assert int(dut.rvalid.value) == 0
    assert int(dut.wt_sel.value) == 0

    # Reads of other registers do not assert the EXT_WT select.
    await FallingEdge(dut.aclk)
    dut.araddr.value = ADDR_CTRL
    dut.arvalid.value = 1
    await Timer(1, unit="ns")
    await RisingEdge(dut.aclk)
    await FallingEdge(dut.aclk)
    dut.arvalid.value = 0
    await Timer(1, unit="ns")
    assert int(dut.rvalid.value) == 1
    assert int(dut.rdata.value) == 0x00000001
    assert int(dut.wt_sel.value) == 0
    dut.rready.value = 1
    await Timer(1, unit="ns")
    await RisingEdge(dut.aclk)
    await FallingEdge(dut.aclk)
    dut.rready.value = 0
    await Timer(1, unit="ns")

    # EXT_WT write: commit cycle pulses sel/wen and drives wrdata; next cycle
    # (BVALID) all are low/zero and the write is not stored in the RF.
    await FallingEdge(dut.aclk)
    dut.awaddr.value = ADDR_WT
    dut.awvalid.value = 1
    dut.wdata.value = 0x5A
    dut.wstrb.value = 0b0001
    dut.wvalid.value = 1
    await Timer(1, unit="ns")
    assert int(dut.awready.value) == 1
    assert int(dut.wready.value) == 1
    assert int(dut.wt_sel.value) == 1
    assert int(dut.wt_wen.value) == 1
    assert int(dut.wt_data_wrdata.value) == 0x5A
    await RisingEdge(dut.aclk)  # commit + downstream samples wen/wrdata
    await FallingEdge(dut.aclk)
    dut.awvalid.value = 0
    dut.wvalid.value = 0
    await Timer(1, unit="ns")
    assert int(dut.bvalid.value) == 1
    assert int(dut.bresp.value) == 0
    assert int(dut.wt_sel.value) == 0
    assert int(dut.wt_wen.value) == 0
    assert int(dut.wt_data_wrdata.value) == 0
    await _complete_b(dut)

    # Write-through data is not stored in the RF; readback stays external.
    assert await _read(dut, ADDR_WT) == 0x000000A5
    dut.wt_data.value = 0x3C
    await Timer(1, unit="ns")
    assert await _read(dut, ADDR_WT) == 0x0000003C
