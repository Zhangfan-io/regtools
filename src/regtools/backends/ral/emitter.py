"""Emit a self-contained UVM 1.2 RAL SystemVerilog package from Module IR."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from regtools.branding import BANNER_LINE, DO_NOT_EDIT, LEGAL_LINE
from regtools.models import AccessType, BusType, Field, Module, Register

_TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"

# AccessType -> UVM 1.2 field access policy string.
# RF_PULSE reuses "WO": reads return 0; volatile=1 marks the self-clearing pulse.
UVM_ACCESS: dict[AccessType, str] = {
    AccessType.RF_RW: "RW",
    AccessType.RF_WO: "WO",
    AccessType.RF_W1C: "W1C",
    AccessType.RF_PULSE: "WO",
    AccessType.RF_STICKY: "W1C",
    AccessType.EXT_STATUS: "RO",
    AccessType.EXT_WT: "RW",
}

# volatile=1 when hardware (or a self-clearing pulse / external fabric) can
# change the value observed through the register model.
UVM_VOLATILE: dict[AccessType, int] = {
    AccessType.RF_RW: 0,
    AccessType.RF_WO: 0,
    AccessType.RF_W1C: 0,
    AccessType.RF_PULSE: 1,
    AccessType.RF_STICKY: 1,
    AccessType.EXT_STATUS: 1,
    AccessType.EXT_WT: 1,
}

# is_rand=1 for software-writable fields; pure external status stays 0.
UVM_IS_RAND: dict[AccessType, int] = {
    AccessType.RF_RW: 1,
    AccessType.RF_WO: 1,
    AccessType.RF_W1C: 1,
    AccessType.RF_PULSE: 1,
    AccessType.RF_STICKY: 1,
    AccessType.EXT_STATUS: 0,
    AccessType.EXT_WT: 1,
}

_READ_ONLY_ACCESS = frozenset({AccessType.EXT_STATUS})
_WRITE_ONLY_ACCESS = frozenset({AccessType.RF_WO, AccessType.RF_PULSE})


@dataclass(frozen=True)
class RalFieldSpec:
    name: str
    width: int
    lsb: int
    access: str
    volatile: int
    reset: str
    has_reset: int
    is_rand: int
    individually_accessible: int


@dataclass(frozen=True)
class RalRegisterSpec:
    name: str
    class_name: str
    base_addr_hex: str
    offset_hex: str
    abs_addr_hex: str
    addr_lit: str
    rights: str
    fields: list[RalFieldSpec]


def ral_filename(module: Module) -> str:
    """Filename: ``{module.name.lower()}_ral_pkg.sv``."""
    return f"{module.name.lower()}_ral_pkg.sv"


def ral_package_name(module: Module) -> str:
    return f"{module.name.lower()}_ral_pkg"


def ral_block_name(module: Module) -> str:
    return f"{module.name.lower()}_reg_block"


def ral_reg_class_name(reg: Register) -> str:
    """Register class keeps the IR register spelling: ``<REG>_reg``."""
    return f"{reg.name}_reg"


def register_map_rights(reg: Register) -> str:
    """uvm_reg_map access rights for ``add_reg``: ``"RO"`` / ``"WO"`` / ``"RW"``.

    All fields EXT_STATUS -> RO; all fields RF_WO/RF_PULSE -> WO; otherwise RW
    (including W1C/sticky registers, which are readable and writable).
    """
    kinds = {f.access_type for f in reg.fields}
    if kinds and kinds <= _READ_ONLY_ACCESS:
        return "RO"
    if kinds and kinds <= _WRITE_ONLY_ACCESS:
        return "WO"
    return "RW"


def field_individually_accessible(reg: Register, field: Field) -> bool:
    """True when every byte lane the field touches is exclusive to it.

    Matches the UVM ``individually_accessible`` meaning: the field is the only
    field in the byte(s) it occupies, so byte enables can select it without
    affecting another field in the same register.
    """
    lane_owners: dict[int, int] = {}
    for fld in reg.fields:
        for lane in range(fld.lsb // 8, fld.msb // 8 + 1):
            lane_owners[lane] = lane_owners.get(lane, 0) + 1
    return all(
        lane_owners[lane] == 1
        for lane in range(field.lsb // 8, field.msb // 8 + 1)
    )


def _reset_literal(field: Field) -> str:
    raw = (field.reset or "").strip()
    if raw.lower().startswith("0x"):
        raw = raw[2:]
    return f"'h{int(raw, 16):X}"


def _ral_register_spec(reg: Register) -> RalRegisterSpec:
    fields = [
        RalFieldSpec(
            name=fld.name,
            width=fld.width,
            lsb=fld.lsb,
            access=UVM_ACCESS[fld.access_type],
            volatile=UVM_VOLATILE[fld.access_type],
            reset=_reset_literal(fld),
            has_reset=1,
            is_rand=UVM_IS_RAND[fld.access_type],
            individually_accessible=int(field_individually_accessible(reg, fld)),
        )
        for fld in reg.fields
    ]
    return RalRegisterSpec(
        name=reg.name,
        class_name=ral_reg_class_name(reg),
        base_addr_hex=f"{reg.base_addr:X}",
        offset_hex=f"{reg.offset:X}",
        abs_addr_hex=f"{reg.abs_addr:X}",
        addr_lit=f"'h{reg.abs_addr:X}",
        rights=register_map_rights(reg),
        fields=fields,
    )


def _jinja_env() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(_TEMPLATE_DIR)),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )


def generate_ral(module: Module) -> str:
    """Generate ``{name}_ral_pkg.sv`` — self-contained UVM 1.2 RAL package.

    Requires a validated Module (calls ``ensure_valid``).
    """
    from regtools.validate import ensure_valid

    module = ensure_valid(module)
    bus = module.bus
    bus_value = bus.value if isinstance(bus, BusType) else str(bus)
    ctx = {
        "description": module.name,
        "banner_line": BANNER_LINE,
        "legal_line": LEGAL_LINE,
        "do_not_edit": DO_NOT_EDIT,
        "bus": bus_value,
        "package_name": ral_package_name(module),
        "block_name": ral_block_name(module),
        "prefix": module.name.lower(),
        "guard": f"{module.name.upper()}_RAL_PKG_SV",
        "data_width": module.data_width,
        "registers": [_ral_register_spec(reg) for reg in module.registers],
    }
    return _jinja_env().get_template("ral_pkg.sv.j2").render(**ctx)
