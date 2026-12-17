"""Shared bit-occupancy helpers for RTL comments and Word bitmaps."""

from __future__ import annotations

from dataclasses import dataclass

from regtools.models import Field, Register


@dataclass(frozen=True)
class BitSegment:
    """Contiguous bits owned by one field, or reserved (``field is None``)."""

    msb: int
    lsb: int
    field: Field | None

    @property
    def is_reserved(self) -> bool:
        return self.field is None


def bit_occupancy(reg: Register, data_width: int = 32) -> list[Field | None]:
    """Per-bit owner (``Field`` or ``None``); index = bit number."""
    cells: list[Field | None] = [None] * data_width
    for fld in reg.fields:
        for b in range(fld.lsb, fld.msb + 1):
            if 0 <= b < data_width:
                cells[b] = fld
    return cells


def reserved_ranges(reg: Register, data_width: int = 32) -> list[tuple[int, int]]:
    """MSB:LSB gaps not covered by fields."""
    cells = bit_occupancy(reg, data_width)
    if all(c is None for c in cells):
        return [(data_width - 1, 0)]
    gaps: list[tuple[int, int]] = []
    i = 0
    while i < data_width:
        if cells[i] is not None:
            i += 1
            continue
        j = i
        while j < data_width and cells[j] is None:
            j += 1
        gaps.append((j - 1, i))
        i = j
    return gaps


def bit_segments(
    reg: Register,
    *,
    msb: int,
    lsb: int,
    data_width: int = 32,
) -> list[BitSegment]:
    """Scan ``msb``→``lsb``; merge consecutive bits with the same owner."""
    if msb < lsb:
        raise ValueError(f"msb ({msb}) must be >= lsb ({lsb})")
    cells = bit_occupancy(reg, data_width)
    segments: list[BitSegment] = []
    b = msb
    while b >= lsb:
        owner = cells[b] if 0 <= b < data_width else None
        end = b
        while end - 1 >= lsb:
            nxt = cells[end - 1] if 0 <= end - 1 < data_width else None
            if nxt is not owner:
                break
            end -= 1
        segments.append(BitSegment(msb=b, lsb=end, field=owner))
        b = end - 1
    return segments


def full_bit_segments(reg: Register, data_width: int = 32) -> list[BitSegment]:
    """Segments from ``data_width-1`` down to ``0`` (detail-table order)."""
    return bit_segments(reg, msb=data_width - 1, lsb=0, data_width=data_width)


def bit_range_label(msb: int, lsb: int) -> str:
    """``Bit12`` or ``Bit31:13``."""
    if msb == lsb:
        return f"Bit{msb}"
    return f"Bit{msb}:{lsb}"


def register_reset_value(reg: Register, data_width: int = 32) -> int:
    """Assemble reset word from field reset hex strings (post-validate)."""
    val = 0
    for fld in reg.fields:
        raw = fld.reset.strip().lower().removeprefix("0x")
        n = int(raw, 16) if raw else 0
        mask = (1 << fld.width) - 1 if fld.width < 32 else 0xFFFFFFFF
        val |= (n & mask) << fld.lsb
    word_mask = (1 << data_width) - 1 if data_width < 32 else 0xFFFFFFFF
    return val & word_mask
