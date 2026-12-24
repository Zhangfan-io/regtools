"""Multi-block Excel workbooks: ``readme`` + one regs-contract sheet per block.

Workbook layout:
- sheet ``readme``: columns ``BLOCK``, ``OFFSET``, ``RANGE`` (hex strings).
  Each row defines a block at byte range ``[OFFSET, OFFSET + RANGE - 1]``.
- one sheet per block whose name equals ``BLOCK``; each uses the existing regs
  column contract, with ``BaseAddr`` optional (defaults to readme ``OFFSET``;
  if present it must equal it). Register ``OffsetAddr`` is relative to the block
  base and must fit inside ``[0, RANGE)``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import load_workbook

from regtools.frontend.excel import (
    _as_str,
    _get,
    _header_map,
    _is_blank_row,
    _parse_sheet_registers,
    parse_addr,
)
from regtools.models import BusType, Module

README_SHEET = "readme"
README_REQUIRED_COLUMNS = ("BLOCK", "OFFSET", "RANGE")


def normalize_block_name(raw: str) -> str:
    """Normalize BLOCK into a valid Module name / output directory stem.

    Trim whitespace, replace characters outside ``[A-Za-z0-9_]`` with ``_``,
    and prefix ``_`` if the result starts with a digit. Case is preserved.
    """
    s = re.sub(r"[^A-Za-z0-9_]", "_", raw.strip())
    if s and s[0].isdigit():
        s = "_" + s
    return s


def is_multiblock_workbook(path: str | Path) -> bool:
    """True for ``readme`` + block-sheet workbooks (``regs`` wins if present)."""
    workbook = load_workbook(Path(path), read_only=True, data_only=True)
    try:
        if "regs" in workbook.sheetnames:
            return False
        return README_SHEET in workbook.sheetnames
    finally:
        workbook.close()


@dataclass
class MultiBlockEntry:
    name: str
    module_name: str
    offset: int
    range: int
    readme_row: int
    module: Module | None = None


@dataclass
class MultiBlockWorkbook:
    entries: list[MultiBlockEntry] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def modules(self) -> list[Module]:
        return [entry.module for entry in self.entries if entry.module is not None]


def load_multiblock_workbook(
    path: str | Path,
    *,
    bus: str | BusType = "apb",
) -> MultiBlockWorkbook:
    """Parse a multi-block workbook into per-block Modules plus diagnostics.

    Content problems (readme/header/overlap/missing sheet/base mismatch/range)
    are collected in ``errors`` with ``Sheet '<name>' row N`` locations instead
    of raising, so `validate` can report all blocks. File/open errors propagate.
    """
    bus_type = BusType.parse(bus)
    workbook = load_workbook(Path(path), data_only=True)
    result = MultiBlockWorkbook()

    if README_SHEET not in workbook.sheetnames:
        result.errors.append(
            f"Sheet {README_SHEET!r} row 1: missing required worksheet"
        )
        return result
    readme = workbook[README_SHEET]
    rows_iter = readme.iter_rows(values_only=True)
    try:
        header_row = next(rows_iter)
    except StopIteration:
        result.errors.append(f"Sheet {README_SHEET!r} row 1: sheet is empty")
        return result

    col_map = _header_map(tuple(header_row))
    missing = [c for c in README_REQUIRED_COLUMNS if c not in col_map]
    if missing:
        result.errors.append(
            f"Sheet {README_SHEET!r} row 1: missing required Excel columns: "
            + ", ".join(missing)
        )
        return result

    seen_raw: dict[str, int] = {}
    seen_module: dict[str, int] = {}
    for row_num, row in enumerate(rows_iter, start=2):
        row_t = tuple(row)
        if _is_blank_row(row_t):
            continue
        loc = f"Sheet {README_SHEET!r} row {row_num}"

        raw_block = _as_str(_get(row_t, col_map, "BLOCK"))
        if raw_block is None:
            result.errors.append(f"{loc}: missing BLOCK")
            continue
        offset_raw = _get(row_t, col_map, "OFFSET")
        offset = parse_addr(offset_raw)
        if offset is None:
            result.errors.append(f"{loc}: cannot parse OFFSET={offset_raw!r}")
            continue
        range_raw = _get(row_t, col_map, "RANGE")
        range_bytes = parse_addr(range_raw)
        if range_bytes is None:
            result.errors.append(f"{loc}: cannot parse RANGE={range_raw!r}")
            continue
        if range_bytes <= 0:
            result.errors.append(
                f"{loc}: RANGE must be positive (got 0x{range_bytes:X})"
            )
            continue

        module_name = normalize_block_name(raw_block)
        if not module_name:
            result.errors.append(
                f"{loc}: BLOCK {raw_block!r} cannot be normalized to a valid identifier"
            )
            continue
        raw_key = raw_block.casefold()
        if raw_key in seen_raw:
            result.errors.append(
                f"{loc}: duplicate BLOCK {raw_block!r} "
                f"(first defined at Sheet {README_SHEET!r} row {seen_raw[raw_key]})"
            )
            continue
        mod_key = module_name.casefold()
        if mod_key in seen_module:
            result.errors.append(
                f"{loc}: BLOCK {raw_block!r} normalizes to duplicate module name "
                f"{module_name!r} (first defined at Sheet {README_SHEET!r} "
                f"row {seen_module[mod_key]})"
            )
            continue
        seen_raw[raw_key] = row_num
        seen_module[mod_key] = row_num
        result.entries.append(
            MultiBlockEntry(
                name=raw_block,
                module_name=module_name,
                offset=offset,
                range=range_bytes,
                readme_row=row_num,
            )
        )

    if not result.entries and not result.errors:
        result.errors.append(f"Sheet {README_SHEET!r} row 1: no BLOCK rows defined")

    # Block byte ranges must not overlap: OFFSET .. OFFSET+RANGE-1.
    for i, first in enumerate(result.entries):
        for second in result.entries[i + 1 :]:
            if (
                first.offset < second.offset + second.range
                and second.offset < first.offset + first.range
            ):
                result.errors.append(
                    f"Sheet {README_SHEET!r} row {second.readme_row}: block "
                    f"{second.name!r} range [0x{second.offset:X}, "
                    f"0x{second.offset + second.range - 1:X}] overlaps block "
                    f"{first.name!r} (Sheet {README_SHEET!r} row {first.readme_row}) "
                    f"range [0x{first.offset:X}, "
                    f"0x{first.offset + first.range - 1:X}]"
                )

    for entry in result.entries:
        if entry.name not in workbook.sheetnames:
            result.errors.append(
                f"Sheet {README_SHEET!r} row {entry.readme_row}: block "
                f"{entry.name!r} worksheet {entry.name!r} not found in workbook"
            )
            continue
        try:
            registers = _parse_sheet_registers(
                workbook[entry.name],
                sheet_name_for_errors=entry.name,
                expected_base_addr=entry.offset,
                range_bytes=entry.range,
            )
        except ValueError as exc:
            result.errors.append(str(exc))
            continue
        if not registers:
            result.errors.append(
                f"Sheet {entry.name!r} row 1: no register rows defined"
            )
            continue
        entry.module = Module(
            name=entry.module_name,
            bus=bus_type,
            registers=registers,
        )

    return result
