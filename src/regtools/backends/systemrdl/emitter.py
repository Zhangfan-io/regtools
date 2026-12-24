"""Emit a SystemRDL 2.0 (``.rdl``) source file from Module IR."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from regtools.branding import BANNER_LINE, DO_NOT_EDIT, LEGAL_LINE
from regtools.models import AccessType, BusType, Field, Module, Register

_TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"


@dataclass(frozen=True)
class RdlAccess:
    """SystemRDL field properties for one IR AccessType.

    SystemRDL 2.0 ``sw``/``hw`` are accesstype enums (``na``/``r``/``w``/``rw``/
    ``rw1``/``w1``); there is no ``w1c`` value. Write-1-to-clear is therefore
    ``sw = rw; onwrite = woclr;``.
    """

    sw: str
    hw: str
    onwrite: str | None = None
    precedence: str | None = None
    singlepulse: bool = False


# AccessType -> SystemRDL 2.0 field properties.
# IR hw_access=R maps to hw=r (hardware observes), WR maps to hw=rw
# (hardware can read/update). Depends on the IR pair via AccessType.
RDL_FIELD_ACCESS: dict[AccessType, RdlAccess] = {
    AccessType.RF_RW: RdlAccess(sw="rw", hw="r"),
    AccessType.RF_WO: RdlAccess(sw="w", hw="r"),
    AccessType.RF_W1C: RdlAccess(sw="rw", hw="r", onwrite="woclr"),
    AccessType.RF_PULSE: RdlAccess(sw="w", hw="r", singlepulse=True),
    AccessType.RF_STICKY: RdlAccess(
        sw="rw", hw="rw", onwrite="woclr", precedence="hw"
    ),
    AccessType.EXT_STATUS: RdlAccess(sw="r", hw="rw"),
    AccessType.EXT_WT: RdlAccess(sw="rw", hw="rw"),
}

# Inline comments emitted for fields whose mapping is an approximation.
RDL_COMMENTS: dict[AccessType, str] = {
    AccessType.RF_PULSE: (
        "RF_PULSE: write triggers single-cycle pulse, reads return 0 (singlepulse)"
    ),
    AccessType.RF_STICKY: (
        "RF_STICKY: HW set wins over SW write-1-clear (precedence = hw)"
    ),
    AccessType.EXT_STATUS: "EXT_STATUS: external status, SW read-only, HW writable",
    AccessType.EXT_WT: (
        "EXT_WT: write-through value lives in external fabric "
        "(modeled as sw = rw, hw = rw)"
    ),
}


@dataclass(frozen=True)
class RdlFieldSpec:
    name: str
    msb: int
    lsb: int
    sw: str
    hw: str
    onwrite: str | None
    precedence: str | None
    singlepulse: bool
    reset: str
    comment: str | None


@dataclass(frozen=True)
class RdlRegisterSpec:
    name: str
    offset_lit: str
    fields: list[RdlFieldSpec]


@dataclass(frozen=True)
class RdlGroupSpec:
    base_addr_lit: str
    offset_lit: str
    inst_name: str
    registers: list[RdlRegisterSpec]


def rdl_filename(module: Module) -> str:
    """Filename: ``{module.name.lower()}.rdl``."""
    return f"{module.name.lower()}.rdl"


def rdl_addrmap_name(module: Module) -> str:
    return module.name.lower()


def _reset_literal(field: Field) -> str:
    raw = (field.reset or "").strip()
    if raw.lower().startswith("0x"):
        raw = raw[2:]
    return f"0x{int(raw, 16):X}"


def _rdl_field_spec(field: Field) -> RdlFieldSpec:
    access_type = field.access_type
    props = RDL_FIELD_ACCESS[access_type]
    return RdlFieldSpec(
        name=field.name,
        msb=field.msb,
        lsb=field.lsb,
        sw=props.sw,
        hw=props.hw,
        onwrite=props.onwrite,
        precedence=props.precedence,
        singlepulse=props.singlepulse,
        reset=_reset_literal(field),
        comment=RDL_COMMENTS.get(access_type),
    )


def _rdl_register_spec(reg: Register, base_addr: int) -> RdlRegisterSpec:
    # SystemRDL addresses are relative to the parent addrmap: use
    # abs_addr - BaseAddr (= Register.offset when BaseAddr is shared).
    rel = reg.abs_addr - base_addr
    return RdlRegisterSpec(
        name=reg.name,
        offset_lit=f"0x{rel:X}",
        fields=[_rdl_field_spec(f) for f in reg.fields],
    )


def _jinja_env() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(_TEMPLATE_DIR)),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )


def generate_systemrdl(module: Module) -> str:
    """Generate ``{name}.rdl`` — SystemRDL 2.0 register description.

    Address convention: SystemRDL ``@`` offsets are relative to the containing
    addrmap. A single-BaseAddr module emits one ``addrmap <name>`` whose implied
    base is that BaseAddr and registers at ``abs_addr - BaseAddr``. A
    multi-BaseAddr module emits a top ``addrmap <name>`` (implied base = min
    BaseAddr) with one nested ``addrmap`` per BaseAddr at
    ``BaseAddr - min_BaseAddr``.

    Requires a validated Module (calls ``ensure_valid``).
    """
    from regtools.validate import ensure_valid

    module = ensure_valid(module)
    bus = module.bus
    bus_value = bus.value if isinstance(bus, BusType) else str(bus)
    bases = sorted({reg.base_addr for reg in module.registers})
    top_base = bases[0]
    multi_base = len(bases) > 1

    groups: list[RdlGroupSpec] = []
    for base in bases:
        regs = [reg for reg in module.registers if reg.base_addr == base]
        groups.append(
            RdlGroupSpec(
                base_addr_lit=f"0x{base:X}",
                offset_lit=f"0x{base - top_base:X}",
                inst_name=f"base_{base:x}",
                registers=[_rdl_register_spec(reg, base) for reg in regs],
            )
        )

    ctx = {
        "description": module.name,
        "banner_line": BANNER_LINE,
        "legal_line": LEGAL_LINE,
        "do_not_edit": DO_NOT_EDIT,
        "bus": bus_value,
        "filename": rdl_filename(module),
        "addrmap_name": rdl_addrmap_name(module),
        "data_width": module.data_width,
        "multi_base": multi_base,
        "base_count": len(bases),
        "top_base_hex": f"0x{top_base:X}",
        "groups": groups,
        "flat_registers": groups[0].registers if not multi_base else [],
    }
    return _jinja_env().get_template("rdl.j2").render(**ctx)
