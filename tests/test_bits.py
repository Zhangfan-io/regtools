"""Tests for shared bit occupancy helpers."""

from __future__ import annotations

from regtools.bits import (
    bit_occupancy,
    bit_range_label,
    bit_segments,
    full_bit_segments,
    register_reset_value,
    reserved_ranges,
)
from regtools.models import Field, HwAccess, Register, SwAccess


def _field(
    name: str,
    msb: int,
    lsb: int,
    *,
    reset: str = "0",
    sw: SwAccess = SwAccess.WR,
    hw: HwAccess = HwAccess.R,
) -> Field:
    return Field(
        name=name,
        msb=msb,
        lsb=lsb,
        width=msb - lsb + 1,
        sw_access=sw,
        hw_access=hw,
        reset=reset,
    )


def test_reserved_and_occupancy() -> None:
    reg = Register(
        name="SECCFGR",
        base_addr=0,
        offset=0,
        fields=[
            _field("CDC2SEC", 12, 12),
            _field("EN", 0, 0, reset="1"),
        ],
    )
    cells = bit_occupancy(reg, 32)
    assert cells[12] is not None and cells[12].name == "CDC2SEC"
    assert cells[0] is not None and cells[0].name == "EN"
    assert cells[13] is None
    assert cells[1] is None

    gaps = reserved_ranges(reg, 32)
    assert (31, 13) in gaps
    assert (11, 1) in gaps

    assert register_reset_value(reg, 32) == 0x1
    assert bit_range_label(12, 12) == "Bit12"
    assert bit_range_label(31, 13) == "Bit31:13"


def test_halfword_segments_merge() -> None:
    reg = Register(
        name="CTRL",
        base_addr=0,
        offset=0,
        fields=[
            _field("WO", 17, 16),
            _field("EN", 0, 0),
        ],
    )
    upper = bit_segments(reg, msb=31, lsb=16, data_width=32)
    # [31:18] reserved, [17:16] WO
    assert upper[0].is_reserved and upper[0].msb == 31 and upper[0].lsb == 18
    assert upper[1].field is not None and upper[1].field.name == "WO"
    assert upper[1].msb == 17 and upper[1].lsb == 16

    full = full_bit_segments(reg, 32)
    names = [s.field.name if s.field else "Res" for s in full]
    assert names == ["Res", "WO", "Res", "EN"]


def test_cross_halfword_field_splits() -> None:
    reg = Register(
        name="R",
        base_addr=0,
        offset=0,
        fields=[_field("WIDE", 20, 10)],
    )
    upper = bit_segments(reg, msb=31, lsb=16, data_width=32)
    lower = bit_segments(reg, msb=15, lsb=0, data_width=32)
    assert any(s.field and s.field.name == "WIDE" and s.lsb == 16 for s in upper)
    assert any(s.field and s.field.name == "WIDE" and s.msb == 15 for s in lower)
