"""Excel frontend: openpyxl register sheet → Module IR."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from regtools.models import (
    BusType,
    Field,
    Module,
    Register,
    access_type_to_pair,
)

REQUIRED_COLUMNS = (
    "RegsName",
    "BaseAddr",
    "OffsetAddr",
    "Fname",
    "Fstart",
    "Fend",
    "Fwidth",
    "AccessType",
    "Freset",
)

EXCEL_HEADERS = (
    *REQUIRED_COLUMNS,
    "Fregtitle",
    "Fregdescription",
    "Ffunction",
    "Fdescription",
    "Open",
)


def parse_addr(value: Any) -> int | None:
    """Parse an address cell.

    Convention matches legacy RegMake: stringify then interpret as **hex**.
    Excel numeric ``208`` → ``0x208`` (not decimal 208).
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, float):
        if not value.is_integer():
            return None
        value = int(value)
    if isinstance(value, int):
        s = str(value)
        try:
            return int(s, 16)
        except ValueError:
            return None
    s = str(value).strip()
    if s == "":
        return None
    if s.lower().startswith("0x"):
        try:
            return int(s, 16)
        except ValueError:
            return None
    try:
        return int(s, 16)
    except ValueError:
        try:
            return int(s, 0)
        except ValueError:
            return None


def is_numeric_addr_cell(value: Any) -> bool:
    """True when Excel stored the address as a number (hex-digit-string pitfall)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def numeric_addr_is_ambiguous(value: Any) -> bool:
    """True when numeric cell's hex-digit parse differs from decimal parse.

    Example: Excel number ``208`` → hex ``0x208`` (520) ≠ decimal 208.
    Pure ``0`` / ``4`` are unambiguous and do not warn.
    """
    if not is_numeric_addr_cell(value):
        return False
    n = int(value)
    s = str(n)
    try:
        as_hex = int(s, 16)
        as_dec = int(s, 10)
    except ValueError:
        return False
    return as_hex != as_dec



def _as_str(value: Any) -> str | None:
    """Normalize a cell to a stripped string, or None if blank."""
    if value is None:
        return None
    if isinstance(value, bool):
        s = str(value)
    elif isinstance(value, float) and value.is_integer():
        s = str(int(value))
    elif isinstance(value, int):
        s = str(value)
    else:
        s = str(value).strip()
    return s if s else None


def _coerce_int(
    value: Any, *, label: str, row: int, loc: str | None = None
) -> int:
    where = loc if loc is not None else f"Row {row}"
    if value is None or (isinstance(value, str) and not str(value).strip()):
        raise ValueError(f"{where}: missing {label}")
    if isinstance(value, bool):
        raise ValueError(f"{where}: invalid {label}={value!r}")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        raise ValueError(f"{where}: {label} must be an integer, got {value!r}")
    s = str(value).strip()
    try:
        return int(s, 0) if s.lower().startswith("0x") else int(s, 10)
    except ValueError as exc:
        raise ValueError(f"{where}: cannot parse {label}={value!r} as int") from exc


def _coerce_reset(value: Any, *, row: int, loc: str | None = None) -> str:
    """Freset as stripped string without ``0x`` prefix."""
    where = loc if loc is not None else f"Row {row}"
    s = _as_str(value)
    if s is None:
        raise ValueError(f"{where}: missing Freset")
    if s.lower().startswith("0x"):
        s = s[2:]
    if not s:
        raise ValueError(f"{where}: missing Freset")
    return s


def _parse_bus(bus: str | BusType) -> BusType:
    return BusType.parse(bus)


def _is_blank_row(row: tuple[Any, ...]) -> bool:
    for cell in row:
        if cell is None:
            continue
        if isinstance(cell, str) and not cell.strip():
            continue
        return False
    return True


def _open_enabled(value: Any) -> bool:
    """True when Excel ``Open`` cell means include this field (value ``1``)."""
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value) == 1
    s = str(value).strip().lower()
    return s in ("1", "true", "yes", "y")


def _header_map(header_row: tuple[Any, ...]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for idx, raw in enumerate(header_row):
        if raw is None:
            continue
        name = str(raw).strip()
        if name:
            mapping[name] = idx
    return mapping


def _get(row: tuple[Any, ...], col_map: dict[str, int], name: str) -> Any:
    idx = col_map.get(name)
    if idx is None or idx >= len(row):
        return None
    return row[idx]


def _parse_sheet_registers(
    sheet,
    *,
    sheet_name_for_errors: str | None = None,
    expected_base_addr: int | None = None,
    range_bytes: int | None = None,
    empty_message: str | None = None,
) -> list[Register]:
    """Parse one regs-contract worksheet into a register list.

    With ``sheet_name_for_errors`` (multi-block mode), diagnostics are prefixed
    with ``Sheet '<name>' row N`` and the sheet may omit ``BaseAddr`` (defaulting
    to ``expected_base_addr``; if present it must equal it). ``range_bytes``
    enforces that each 32-bit register fits inside ``[0, RANGE)``.
    Without it, legacy single-table behavior/messages are preserved.
    """
    rows_iter = sheet.iter_rows(values_only=True)
    try:
        header_row = next(rows_iter)
    except StopIteration as exc:
        if empty_message is not None:
            raise ValueError(empty_message) from exc
        if sheet_name_for_errors is not None:
            raise ValueError(
                f"Sheet {sheet_name_for_errors!r} row 1: sheet is empty"
            ) from exc
        raise ValueError("Excel sheet is empty") from exc

    col_map = _header_map(tuple(header_row))
    required = REQUIRED_COLUMNS
    if expected_base_addr is not None:
        required = tuple(c for c in required if c != "BaseAddr")
    missing = [c for c in required if c not in col_map]
    if missing:
        if sheet_name_for_errors is not None:
            raise ValueError(
                f"Sheet {sheet_name_for_errors!r} row 1: missing required Excel "
                "columns: " + ", ".join(missing)
            )
        raise ValueError("Missing required Excel columns: " + ", ".join(missing))

    def _loc(row_num: int) -> str:
        if sheet_name_for_errors is None:
            return f"Row {row_num}"
        return f"Sheet {sheet_name_for_errors!r} row {row_num}"

    registers: list[Register] = []
    reg_index: dict[str, int] = {}
    last_regs_name: str | None = None

    for row_num, row in enumerate(rows_iter, start=2):
        row_t = tuple(row)
        if _is_blank_row(row_t):
            continue
        loc = _loc(row_num)

        # Open column present → only Open==1 rows become fields; absent → include all.
        if "Open" in col_map and not _open_enabled(_get(row_t, col_map, "Open")):
            continue

        regs_name = _as_str(_get(row_t, col_map, "RegsName"))
        if regs_name is None:
            raise ValueError(f"{loc}: missing RegsName")

        if regs_name in reg_index and last_regs_name != regs_name:
            raise ValueError(
                f"{loc}: register {regs_name!r} fields must be contiguous "
                f"(same RegsName reappeared after other registers)"
            )
        last_regs_name = regs_name

        fname = _as_str(_get(row_t, col_map, "Fname"))
        if fname is None:
            raise ValueError(f"{loc}: missing Fname")

        base_raw = _get(row_t, col_map, "BaseAddr")
        offset_raw = _get(row_t, col_map, "OffsetAddr")
        if expected_base_addr is not None:
            if base_raw is None or _as_str(base_raw) is None:
                base_addr = expected_base_addr
            else:
                base_addr = parse_addr(base_raw)
                if base_addr is None:
                    raise ValueError(f"{loc}: cannot parse BaseAddr={base_raw!r}")
                if base_addr != expected_base_addr:
                    raise ValueError(
                        f"{loc}: BaseAddr 0x{base_addr:X} does not match readme "
                        f"OFFSET 0x{expected_base_addr:X}"
                    )
        else:
            base_addr = parse_addr(base_raw)
            if base_addr is None:
                raise ValueError(
                    f"{loc}: cannot parse BaseAddr={base_raw!r}"
                )
        offset = parse_addr(offset_raw)
        if offset is None:
            raise ValueError(
                f"{loc}: cannot parse OffsetAddr={offset_raw!r}"
            )
        if range_bytes is not None:
            word_bytes = 4  # 32-bit register word (data_width must be 32)
            if offset < 0 or offset + word_bytes > range_bytes:
                raise ValueError(
                    f"{loc}: register {regs_name!r} offset 0x{offset:X} "
                    f"(+{word_bytes} bytes) is outside block RANGE "
                    f"0x{range_bytes:X} [0, 0x{range_bytes:X})"
                )
        addr_numeric = numeric_addr_is_ambiguous(base_raw) or numeric_addr_is_ambiguous(
            offset_raw
        )

        msb = _coerce_int(
            _get(row_t, col_map, "Fstart"), label="Fstart", row=row_num, loc=loc
        )
        lsb = _coerce_int(
            _get(row_t, col_map, "Fend"), label="Fend", row=row_num, loc=loc
        )
        width = _coerce_int(
            _get(row_t, col_map, "Fwidth"), label="Fwidth", row=row_num, loc=loc
        )

        access_raw = _as_str(_get(row_t, col_map, "AccessType"))
        if access_raw is None:
            raise ValueError(f"{loc}: missing AccessType")
        try:
            sw_access, hw_access = access_type_to_pair(access_raw)
        except ValueError as exc:
            raise ValueError(f"{loc}: {exc}") from exc

        reset = _coerce_reset(_get(row_t, col_map, "Freset"), row=row_num, loc=loc)

        function = _as_str(_get(row_t, col_map, "Ffunction")) if "Ffunction" in col_map else None
        description = (
            _as_str(_get(row_t, col_map, "Fdescription")) if "Fdescription" in col_map else None
        )

        fld = Field(
            name=fname,
            msb=msb,
            lsb=lsb,
            width=width,
            sw_access=sw_access,
            hw_access=hw_access,
            reset=reset,
            function=function,
            description=description,
            source_row=row_num,
        )

        title = _as_str(_get(row_t, col_map, "Fregtitle")) if "Fregtitle" in col_map else None
        reg_desc = (
            _as_str(_get(row_t, col_map, "Fregdescription"))
            if "Fregdescription" in col_map
            else None
        )

        if regs_name not in reg_index:
            registers.append(
                Register(
                    name=regs_name,
                    base_addr=base_addr,
                    offset=offset,
                    title=title,
                    description=reg_desc,
                    fields=[fld],
                    addr_from_numeric_cell=addr_numeric,
                    source_row=row_num,
                )
            )
            reg_index[regs_name] = len(registers) - 1
        else:
            reg = registers[reg_index[regs_name]]
            if reg.base_addr != base_addr or reg.offset != offset:
                raise ValueError(
                    f"{loc}: register {regs_name!r} BaseAddr/OffsetAddr mismatch: "
                    f"first seen (0x{reg.base_addr:X}, 0x{reg.offset:X}), "
                    f"got (0x{base_addr:X}, 0x{offset:X})"
                )
            if addr_numeric:
                reg.addr_from_numeric_cell = True
            if reg.title is None and title is not None:
                reg.title = title
            if reg.description is None and reg_desc is not None:
                reg.description = reg_desc
            reg.fields.append(fld)

    return registers


def load_excel(
    path: str | Path,
    *,
    bus: str | BusType = "apb",
    module_name: str | None = None,
) -> Module:
    """Load a single-table register Excel workbook into a Module IR.

    Prefers a sheet named ``regs``; otherwise uses the active sheet.
    Multi-block workbooks (``readme`` + block sheets) must be loaded through
    ``regtools.frontend.multiblock`` / ``load_modules`` instead.
    Does not run structural validation — that belongs in ``regtools.validate``
    (also invoked by generators).
    """
    excel_path = Path(path)
    bus_type = _parse_bus(bus)

    workbook = load_workbook(excel_path, data_only=True)
    if "regs" not in workbook.sheetnames and "readme" in workbook.sheetnames:
        raise ValueError(
            f"{excel_path}: multi-block workbook detected (readme sheet); "
            "use load_modules()/load_input() or the regtools CLI"
        )
    if "regs" in workbook.sheetnames:
        sheet = workbook["regs"]
    else:
        sheet = workbook.active
    if sheet is None:
        raise ValueError(f"Workbook has no usable sheet: {excel_path}")

    registers = _parse_sheet_registers(
        sheet,
        empty_message=f"Excel sheet is empty: {excel_path}",
    )

    name = module_name if module_name is not None else excel_path.stem
    return Module(name=name, bus=bus_type, registers=registers)
