"""Structural validation for Module IR."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .models import (
    SUPPORTED_ACCESS_PAIRS,
    Field,
    Module,
    Register,
    port_kind_for,
)

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_C_KEYWORDS = frozenset(
    {
        "auto",
        "break",
        "case",
        "char",
        "const",
        "continue",
        "default",
        "do",
        "double",
        "else",
        "enum",
        "extern",
        "float",
        "for",
        "goto",
        "if",
        "inline",
        "int",
        "long",
        "register",
        "restrict",
        "return",
        "short",
        "signed",
        "sizeof",
        "static",
        "struct",
        "switch",
        "typedef",
        "union",
        "unsigned",
        "void",
        "volatile",
        "while",
    }
)
# IEEE 1364-2005 keywords that break generated RTL if used as identifiers.
_VERILOG_KEYWORDS = frozenset(
    {
        "always",
        "and",
        "assign",
        "automatic",
        "begin",
        "buf",
        "bufif0",
        "bufif1",
        "case",
        "casex",
        "casez",
        "cell",
        "cmos",
        "config",
        "deassign",
        "default",
        "defparam",
        "design",
        "disable",
        "edge",
        "else",
        "end",
        "endcase",
        "endconfig",
        "endfunction",
        "endgenerate",
        "endmodule",
        "endprimitive",
        "endspecify",
        "endtable",
        "endtask",
        "event",
        "for",
        "force",
        "forever",
        "fork",
        "function",
        "generate",
        "genvar",
        "highz0",
        "highz1",
        "if",
        "ifnone",
        "initial",
        "inout",
        "input",
        "instance",
        "integer",
        "join",
        "large",
        "liblist",
        "library",
        "localparam",
        "macromodule",
        "medium",
        "module",
        "nand",
        "negedge",
        "nmos",
        "nor",
        "noshowcancelled",
        "not",
        "notif0",
        "notif1",
        "or",
        "output",
        "parameter",
        "pmos",
        "posedge",
        "primitive",
        "pull0",
        "pull1",
        "pulldown",
        "pullup",
        "pulsestyle_ondetect",
        "pulsestyle_onevent",
        "rcmos",
        "real",
        "realtime",
        "reg",
        "release",
        "repeat",
        "rnmos",
        "rpmos",
        "rtran",
        "rtranif0",
        "rtranif1",
        "scalared",
        "showcancelled",
        "signed",
        "small",
        "specify",
        "specparam",
        "strong0",
        "strong1",
        "supply0",
        "supply1",
        "table",
        "task",
        "time",
        "tran",
        "tranif0",
        "tranif1",
        "tri",
        "tri0",
        "tri1",
        "triand",
        "trior",
        "trireg",
        "unsigned",
        "use",
        "uwire",
        "vectored",
        "wait",
        "wand",
        "weak0",
        "weak1",
        "while",
        "wire",
        "wor",
        "xnor",
        "xor",
    }
)


def _is_verilog_keyword(name: str) -> bool:
    return name.lower() in _VERILOG_KEYWORDS


def _check_ident_name(
    name: str,
    loc: str,
    report: ValidationReport,
    *,
    allow_c_keyword_warning: bool = True,
) -> None:
    """Append errors/warnings for identifier / keyword misuse."""
    if not _IDENT_RE.match(name):
        report.errors.append(
            f"{loc}: name is not a valid identifier (use [A-Za-z_][A-Za-z0-9_]*)"
        )
        return
    if _is_verilog_keyword(name):
        report.errors.append(
            f"{loc}: name {name!r} is a Verilog keyword (illegal in generated RTL)"
        )
    elif allow_c_keyword_warning and name.lower() in _C_KEYWORDS:
        report.warnings.append(f"{loc}: name is a C keyword (awkward in headers)")

@dataclass
class ValidationReport:
    """Validation outcome: errors block generate; warnings are advisory."""

    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
        }


class ValidationError(Exception):
    """Raised when IR validation fails."""

    def __init__(self, errors: list[str], warnings: list[str] | None = None) -> None:
        self.errors = list(errors)
        self.warnings = list(warnings or [])
        if not self.errors:
            msg = "validation failed"
        elif len(self.errors) == 1:
            msg = self.errors[0]
        else:
            msg = f"{len(self.errors)} validation errors:\n" + "\n".join(
                f"  - {e}" for e in self.errors
            )
        super().__init__(msg)


def _field_loc(reg: Register, fld: Field) -> str:
    base = f"register {reg.name!r} field {fld.name!r}"
    if fld.source_row is not None:
        return f"{base} (Excel row {fld.source_row})"
    return base


def _reg_loc(reg: Register) -> str:
    rows = [f.source_row for f in reg.fields if f.source_row is not None]
    if rows:
        return f"register {reg.name!r} (Excel row {min(rows)})"
    return f"register {reg.name!r}"


def validate_module(module: Module) -> list[str]:
    """Return error strings only. Prefer ``validate_report`` for warnings too."""
    return validate_report(module).errors


def validate_report(module: Module) -> ValidationReport:
    """Validate IR against Excel/RTL/C-header contracts."""
    report = ValidationReport()
    data_width = module.data_width

    if not module.name or not str(module.name).strip():
        report.errors.append("module name must be non-empty")
    else:
        _check_ident_name(str(module.name), "module name", report)

    # RTL templates and C headers assume 32-bit register words.
    if data_width != 32:
        report.errors.append(
            f"data_width must be 32 (got {data_width}); "
            f"RTL/C backends are fixed to 32-bit register words"
        )

    if module.addr_width < 1 or module.addr_width > 32:
        report.errors.append(f"addr_width {module.addr_width} out of range 1..32")

    if not module.registers:
        report.errors.append("module has no registers")
        return report

    bases = {r.base_addr for r in module.registers}
    if len(bases) > 1:
        base_list = ", ".join(f"0x{b:X}" for b in sorted(bases))
        report.warnings.append(
            f"multiple BaseAddr values in one module ({base_list}); "
            f"C header emits BASE_N_ADDR + absolute ADDR + per-base OFFSET "
            f"(no single BASE_ADDR)"
        )

    abs_owners: dict[int, str] = {}
    decode_owners: dict[int, str] = {}
    reg_names_lower: dict[str, str] = {}
    used_signals: dict[str, str] = {}

    for reg in module.registers:
        _validate_register(
            module,
            reg,
            data_width,
            abs_owners,
            decode_owners,
            reg_names_lower,
            used_signals,
            report,
        )

    return report


def _validate_register(
    module: Module,
    reg: Register,
    data_width: int,
    abs_owners: dict[int, str],
    decode_owners: dict[int, str],
    reg_names_lower: dict[str, str],
    used_signals: dict[str, str],
    report: ValidationReport,
) -> None:
    rloc = _reg_loc(reg)

    if not reg.name:
        report.errors.append("register name must be non-empty")
        return

    _check_ident_name(reg.name, rloc, report)

    if reg.addr_from_numeric_cell:
        report.warnings.append(
            f"{rloc}: BaseAddr/OffsetAddr came from an Excel numeric cell; "
            f"parsed as hex digit string → base=0x{reg.base_addr:X} "
            f"offset=0x{reg.offset:X}. "
            f"Prefer text cells like '0x40050000' (see docs/EXCEL_AUTHORING.md)"
        )

    key = reg.name.lower()
    prev = reg_names_lower.get(key)
    if prev is not None:
        report.errors.append(
            f"duplicate register name {reg.name!r} (conflicts with {prev!r})"
        )
    else:
        reg_names_lower[key] = reg.name

    if not reg.fields:
        report.errors.append(f"{rloc}: must have at least one field")
        return

    abs_addr = reg.abs_addr
    owner = abs_owners.get(abs_addr)
    if owner is not None and owner != reg.name:
        report.errors.append(
            f"absolute address collision at 0x{abs_addr:X}: "
            f"registers {owner!r} and {reg.name!r}"
        )
    else:
        abs_owners[abs_addr] = reg.name

    decode = reg.decode_addr(module.addr_width)
    d_owner = decode_owners.get(decode)
    if d_owner is not None and d_owner != reg.name:
        report.errors.append(
            f"decode-address collision at {module.addr_width}'h{decode:X} "
            f"(abs masked to {module.addr_width} bits): "
            f"registers {d_owner!r} and {reg.name!r}"
        )
    else:
        decode_owners[decode] = reg.name

    if abs_addr % (data_width // 8) != 0:
        report.warnings.append(
            f"{rloc}: absolute address 0x{abs_addr:X} "
            f"is not {data_width // 8}-byte aligned"
        )

    sel = f"{reg.signal_prefix}_sel"
    if _is_verilog_keyword(sel):
        report.errors.append(
            f"{rloc}: derived signal {sel!r} is a Verilog keyword"
        )
    prior = used_signals.get(sel)
    if prior:
        report.errors.append(
            f"signal name collision {sel!r}: used by {prior} and {rloc}"
        )
    else:
        used_signals[sel] = rloc

    if reg.has_ext_wt:
        wen = f"{reg.signal_prefix}_wen"
        prior_w = used_signals.get(wen)
        if prior_w:
            report.errors.append(
                f"signal name collision {wen!r}: used by {prior_w} and {rloc}"
            )
        else:
            used_signals[wen] = rloc

    occupied: list[tuple[int, int, str]] = []
    field_names_lower: dict[str, str] = {}
    prev_lsb: int | None = None

    for fld in reg.fields:
        _validate_field(
            reg, fld, data_width, occupied, field_names_lower, used_signals, report
        )
        # Excel/RTL convention: fields listed MSB → LSB
        if prev_lsb is not None and fld.msb > prev_lsb:
            report.errors.append(
                f"{_field_loc(reg, fld)}: fields must be in MSB→LSB order; "
                f"msb={fld.msb} appears after previous lsb={prev_lsb}"
            )
        prev_lsb = fld.lsb


def _validate_field(
    reg: Register,
    fld: Field,
    data_width: int,
    occupied: list[tuple[int, int, str]],
    field_names_lower: dict[str, str],
    used_signals: dict[str, str],
    report: ValidationReport,
) -> None:
    loc = _field_loc(reg, fld)

    if not fld.name:
        report.errors.append(f"register {reg.name!r}: field name must be non-empty")
        return

    _check_ident_name(fld.name, loc, report)

    fkey = fld.name.lower()
    if fkey in field_names_lower:
        report.errors.append(
            f"register {reg.name!r}: duplicate field name {fld.name!r}"
        )
    else:
        field_names_lower[fkey] = fld.name

    expected_width = fld.msb - fld.lsb + 1
    if fld.width != expected_width:
        report.errors.append(
            f"{loc}: width {fld.width} != msb-lsb+1 ({expected_width})"
        )

    if not (0 <= fld.lsb <= fld.msb < data_width):
        report.errors.append(
            f"{loc}: bits [{fld.msb}:{fld.lsb}] outside "
            f"0..{data_width - 1} (require 0 <= lsb <= msb < {data_width})"
        )

    pair = (fld.sw_access, fld.hw_access)
    if pair not in SUPPORTED_ACCESS_PAIRS:
        report.errors.append(
            f"{loc}: unsupported access pair "
            f"(sw={fld.sw_access.value}, hw={fld.hw_access.value})"
        )
    else:
        try:
            port_kind_for(fld.sw_access, fld.hw_access)
        except ValueError as exc:
            report.errors.append(f"{loc}: {exc}")

    _validate_reset(loc, fld, report)

    sig = fld.signal_name(reg.name)
    if _is_verilog_keyword(sig):
        report.errors.append(
            f"{loc}: derived signal {sig!r} is a Verilog keyword"
        )
    prior = used_signals.get(sig)
    if prior:
        report.errors.append(
            f"signal name collision {sig!r}: used by {prior} and {loc}"
        )
    else:
        used_signals[sig] = loc

    if fld.is_ext_wt:
        wr = f"{sig}_wrdata"
        if _is_verilog_keyword(wr):
            report.errors.append(
                f"{loc}: derived signal {wr!r} is a Verilog keyword"
            )
        prior_w = used_signals.get(wr)
        if prior_w:
            report.errors.append(
                f"signal name collision {wr!r}: used by {prior_w} and {loc}"
            )
        else:
            used_signals[wr] = loc

    if fld.is_rf_sticky:
        hwset = f"{sig}_set"
        if _is_verilog_keyword(hwset):
            report.errors.append(
                f"{loc}: derived signal {hwset!r} is a Verilog keyword"
            )
        prior_s = used_signals.get(hwset)
        if prior_s:
            report.errors.append(
                f"signal name collision {hwset!r}: used by {prior_s} and {loc}"
            )
        else:
            used_signals[hwset] = loc

    for o_lsb, o_msb, o_name in occupied:
        if not (fld.msb < o_lsb or fld.lsb > o_msb):
            report.errors.append(
                f"register {reg.name!r}: bit overlap between fields "
                f"{o_name!r} [{o_msb}:{o_lsb}] and {fld.name!r} [{fld.msb}:{fld.lsb}]"
            )
    occupied.append((fld.lsb, fld.msb, fld.name))


def _validate_reset(loc: str, fld: Field, report: ValidationReport) -> None:
    raw = (fld.reset or "").strip()
    if raw == "":
        report.errors.append(f"{loc}: reset value is empty")
        return
    if raw.lower().startswith("0x"):
        raw = raw[2:]
    try:
        value = int(raw, 16)
    except ValueError:
        report.errors.append(
            f"{loc}: reset {fld.reset!r} is not a valid hex value"
        )
        return
    if value < 0:
        report.errors.append(f"{loc}: reset {fld.reset!r} must be non-negative")
        return
    max_val = (1 << fld.width) - 1 if fld.width < 64 else None
    if max_val is not None and value > max_val:
        report.errors.append(
            f"{loc}: reset 0x{value:X} does not fit in {fld.width} bits "
            f"(max 0x{max_val:X})"
        )


def ensure_valid(module: Module) -> Module:
    """Raise ``ValidationError`` if invalid; otherwise return ``module``."""
    report = validate_report(module)
    if report.errors:
        raise ValidationError(report.errors, report.warnings)
    return module
