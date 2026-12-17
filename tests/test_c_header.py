"""Tests for C header backend."""

from __future__ import annotations

from regtools.backends.c_header import generate_c_header, header_filename
from regtools.models import BusType, Field, HwAccess, Module, Register, SwAccess


def _field(
    name: str,
    msb: int,
    lsb: int,
    sw: SwAccess = SwAccess.WR,
    hw: HwAccess = HwAccess.R,
    reset: str = "0",
) -> Field:
    return Field(
        name=name,
        msb=msb,
        lsb=lsb,
        width=msb - lsb + 1,
        sw_access=sw,
        hw_access=hw,
        reset=reset,
        function="demo",
    )


def test_c_header_macros() -> None:
    mod = Module(
        name="demo",
        bus=BusType.APB,
        registers=[
            Register(
                name="CTRL",
                base_addr=0x40050000,
                offset=0x0,
                title="Control",
                fields=[
                    _field("STAT", 16, 16, SwAccess.R, HwAccess.WR),
                    _field("MODE", 9, 8, reset="3"),
                    _field("ENABLE", 0, 0),
                ],
            ),
            Register(
                name="DATA",
                base_addr=0x40050000,
                offset=0x4,
                fields=[_field("VALUE", 7, 0, reset="A5")],
            ),
        ],
    )
    text = generate_c_header(mod)
    assert header_filename(mod) == "demo_regs.h"
    assert "#define DEMO_BASE_ADDR  0x40050000u" in text
    assert "#define DEMO_CTRL_OFFSET  0x0u" in text
    assert "#define DEMO_DATA_OFFSET  0x4u" in text
    assert "#define DEMO_CTRL_ENABLE_Pos  0u" in text
    assert "#define DEMO_CTRL_MODE_Pos  8u" in text
    assert "DEMO_CTRL_MODE_Msk" in text
    assert "DEMO_CTRL_MODE_Get" in text
    assert "DEMO_CTRL_MODE_Set" in text
    # RO field: Get yes, Set no
    assert "DEMO_CTRL_STAT_Get" in text
    assert "DEMO_CTRL_STAT_Set" not in text
    assert "(*(volatile uint32_t *)" in text


def test_c_header_w1c_clr_not_set() -> None:
    mod = Module(
        name="irq",
        bus=BusType.APB,
        registers=[
            Register(
                name="STAT",
                base_addr=0x1000,
                offset=0,
                fields=[
                    _field("GO", 8, 8, SwAccess.W_PULSE, HwAccess.R),
                    _field("STICKY", 1, 1, SwAccess.W1C, HwAccess.WR),
                    _field("FLAG", 0, 0, SwAccess.W1C, HwAccess.R),
                ],
            )
        ],
    )
    text = generate_c_header(mod)
    assert "IRQ_STAT_FLAG_Clr(val)" in text
    assert "IRQ_STAT_STICKY_Clr(val)" in text
    assert "IRQ_STAT_FLAG_Set" not in text
    assert "IRQ_STAT_STICKY_Set" not in text
    assert "IRQ_STAT_GO_Set" in text
    assert "write 1s in val to clear" in text


def test_c_header_omits_cjk_comments() -> None:
    mod = Module(
        name="rcc",
        bus=BusType.APB,
        registers=[
            Register(
                name="CR",
                base_addr=0x4005A000,
                offset=0x0,
                title="时钟控制寄存器",
                fields=[
                    Field(
                        name="PLLON",
                        msb=28,
                        lsb=28,
                        width=1,
                        sw_access=SwAccess.WR,
                        hw_access=HwAccess.R,
                        reset="0",
                        function="时钟使能",
                    ),
                    Field(
                        name="HSEON",
                        msb=17,
                        lsb=17,
                        width=1,
                        sw_access=SwAccess.WR,
                        hw_access=HwAccess.R,
                        reset="0",
                        function="HSE enable",
                    ),
                ],
            )
        ],
    )
    text = generate_c_header(mod)
    assert "时钟" not in text
    assert "/* CR: " not in text
    assert "/* CR.PLLON [28:28] RF_RW reset=0x0 */" in text
    assert "/* CR.HSEON [17:17] RF_RW reset=0x0 - HSE enable */" in text


def test_c_header_write_through_note() -> None:
    mod = Module(
        name="wt",
        bus=BusType.APB,
        registers=[
            Register(
                name="FIFO",
                base_addr=0,
                offset=0,
                fields=[_field("DATA", 7, 0, SwAccess.WR, HwAccess.WR)],
            )
        ],
    )
    text = generate_c_header(mod)
    assert "EXT_WT fields use *_wen" in text


def test_c_header_multi_base_grouping() -> None:
    mod = Module(
        name="sys",
        bus=BusType.APB,
        registers=[
            Register(
                name="A",
                base_addr=0x1000,
                offset=0x0,
                fields=[_field("F", 0, 0)],
            ),
            Register(
                name="B",
                base_addr=0x2000,
                offset=0x4,
                fields=[_field("G", 0, 0)],
            ),
            Register(
                name="C",
                base_addr=0x1000,
                offset=0x8,
                fields=[_field("H", 0, 0)],
            ),
        ],
    )
    text = generate_c_header(mod)
    assert "SYS_BASE_0_ADDR  0x00001000u" in text
    assert "SYS_BASE_1_ADDR  0x00002000u" in text
    assert "BaseAddr 0x00001000" in text
    assert "SYS_A_ADDR    0x00001000u" in text
    assert "SYS_B_ADDR    0x00002004u" in text
    assert "SYS_BASE_ADDR" not in text


def test_c_header_smoke_examples() -> None:
    from pathlib import Path

    import pytest

    from regtools.frontend.excel import load_excel
    from regtools.validate import ensure_valid

    root = Path(__file__).resolve().parents[1]
    xlsx = root / "examples" / "rcc_full.xlsx"
    if not xlsx.is_file():
        pytest.skip("examples/rcc_full.xlsx not found")
    mod = ensure_valid(load_excel(xlsx, module_name="rcc", bus=BusType.APB))
    text = generate_c_header(mod)
    assert "RCC_BASE_ADDR" in text
    assert text.count("_Pos") > 10
