"""Emit an IP-XACT 1685-2014 component XML with memoryMaps from Module IR."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass

from regtools.branding import BANNER_LINE, DO_NOT_EDIT, LEGAL_LINE
from regtools.models import AccessType, BusType, Field, Module, Register

IPXACT_NS = "http://www.accellera.org/XMLSchema/IPXACT/1685-2014"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
SCHEMA_LOCATION = f"{IPXACT_NS} {IPXACT_NS}/index.xsd"

DEFAULT_VENDOR = "zhangfan.io"
DEFAULT_LIBRARY = "autointeg"
DEFAULT_VERSION = "1.0"
DEFAULT_MEMORY_MAP_NAME = "default_map"

# AccessType -> IP-XACT 2014 field access enum. W1C/sticky additionally get
# modifiedWriteValue=oneToClear.
IPXACT_FIELD_ACCESS: dict[AccessType, str] = {
    AccessType.RF_RW: "read-write",
    AccessType.RF_WO: "write-only",
    AccessType.RF_W1C: "read-write",
    AccessType.RF_PULSE: "write-only",
    AccessType.RF_STICKY: "read-write",
    AccessType.EXT_STATUS: "read-only",
    AccessType.EXT_WT: "read-write",
}

# Fields whose value can change without a software write (or self-clears).
IPXACT_VOLATILE: frozenset[AccessType] = frozenset(
    {
        AccessType.RF_PULSE,
        AccessType.RF_STICKY,
        AccessType.EXT_STATUS,
        AccessType.EXT_WT,
    }
)

# Software write-1-to-clear fields.
IPXACT_W1C: frozenset[AccessType] = frozenset(
    {AccessType.RF_W1C, AccessType.RF_STICKY}
)

_READ_ONLY_ACCESS = frozenset({AccessType.EXT_STATUS})
_WRITE_ONLY_ACCESS = frozenset({AccessType.RF_WO, AccessType.RF_PULSE})


@dataclass(frozen=True)
class IpxactVlnv:
    """IP-XACT VLNV identifier; ``name=None`` means ``module.name``."""

    vendor: str = DEFAULT_VENDOR
    library: str = DEFAULT_LIBRARY
    name: str | None = None
    version: str = DEFAULT_VERSION


@dataclass(frozen=True)
class _AddressBlock:
    name: str
    base_addr: int
    range_bytes: int
    registers: list[Register]


def ipxact_filename(module: Module) -> str:
    """Filename: ``{module.name.lower()}.xml``."""
    return f"{module.name.lower()}.xml"


def register_access(reg: Register) -> str:
    """Register-level IP-XACT access: read-only / write-only / read-write.

    All fields EXT_STATUS -> read-only; all fields RF_WO/RF_PULSE -> write-only;
    otherwise read-write (including W1C/sticky registers).
    """
    kinds = {f.access_type for f in reg.fields}
    if kinds and kinds <= _READ_ONLY_ACCESS:
        return "read-only"
    if kinds and kinds <= _WRITE_ONLY_ACCESS:
        return "write-only"
    return "read-write"


def _reset_value(field: Field) -> int:
    raw = (field.reset or "").strip()
    if raw.lower().startswith("0x"):
        raw = raw[2:]
    return int(raw, 16)


def _next_power_of_two(value: int) -> int:
    value = max(value, 1)
    return 1 << (value - 1).bit_length()


def _address_blocks(module: Module) -> list[_AddressBlock]:
    """Group registers by BaseAddr: one IP-XACT addressBlock per BaseAddr."""
    bases = sorted({reg.base_addr for reg in module.registers})
    word_bytes = module.data_width // 8
    multi = len(bases) > 1
    blocks: list[_AddressBlock] = []
    for base in bases:
        regs = [reg for reg in module.registers if reg.base_addr == base]
        max_end = max((reg.abs_addr - base) + word_bytes for reg in regs)
        # Cover max(offset + word_bytes) and round up to a power-of-two range
        # (always a multiple of word_bytes >= 4) for common IP-XACT consumers.
        range_bytes = _next_power_of_two(max_end)
        name = f"{module.name.lower()}_regs"
        if multi:
            name = f"{module.name.lower()}_regs_{base:x}"
        blocks.append(
            _AddressBlock(
                name=name,
                base_addr=base,
                range_bytes=range_bytes,
                registers=regs,
            )
        )
    return blocks


def _q(tag: str) -> str:
    return f"{{{IPXACT_NS}}}{tag}"


def _add(parent: ET.Element, tag: str, text: str | None = None) -> ET.Element:
    el = ET.SubElement(parent, _q(tag))
    if text is not None:
        el.text = text
    return el


def _add_field(parent: ET.Element, field: Field) -> None:
    access_type = field.access_type
    fe = _add(parent, "field")
    _add(fe, "name", field.name)
    _add(fe, "bitOffset", str(field.lsb))
    resets = _add(fe, "resets")
    reset = _add(resets, "reset")
    _add(reset, "value", f"0x{_reset_value(field):X}")
    _add(fe, "bitWidth", str(field.width))
    _add(fe, "volatile", "true" if access_type in IPXACT_VOLATILE else "false")
    _add(fe, "access", IPXACT_FIELD_ACCESS[access_type])
    if access_type in IPXACT_W1C:
        _add(fe, "modifiedWriteValue", "oneToClear")


def generate_ipxact(module: Module, vlnv: IpxactVlnv | None = None) -> str:
    """Generate ``{name}.xml`` — IP-XACT 1685-2014 component (memoryMap only).

    VLNV defaults: vendor ``zhangfan.io``, library ``autointeg``, name
    ``module.name``, version ``1.0``. One memoryMap ``default_map`` is emitted
    with one addressBlock per BaseAddr group; addressBlock baseAddress is the
    IR BaseAddr and register addressOffset is relative to that BaseAddr.

    Requires a validated Module (calls ``ensure_valid``).
    """
    from regtools.validate import ensure_valid

    module = ensure_valid(module)
    bus = module.bus
    bus_value = bus.value if isinstance(bus, BusType) else str(bus)
    vlnv = vlnv or IpxactVlnv()
    vlnv_name = vlnv.name if vlnv.name is not None else module.name

    ET.register_namespace("ipxact", IPXACT_NS)
    ET.register_namespace("xsi", XSI_NS)
    root = ET.Element(_q("component"))
    root.set(f"{{{XSI_NS}}}schemaLocation", SCHEMA_LOCATION)
    _add(root, "vendor", vlnv.vendor)
    _add(root, "library", vlnv.library)
    _add(root, "name", vlnv_name)
    _add(root, "version", vlnv.version)

    memory_maps = _add(root, "memoryMaps")
    memory_map = _add(memory_maps, "memoryMap")
    _add(memory_map, "name", DEFAULT_MEMORY_MAP_NAME)
    for block in _address_blocks(module):
        ab = _add(memory_map, "addressBlock")
        _add(ab, "name", block.name)
        _add(ab, "baseAddress", f"0x{block.base_addr:X}")
        _add(ab, "range", f"0x{block.range_bytes:X}")
        _add(ab, "width", str(module.data_width))
        _add(ab, "usage", "register")
        for reg in block.registers:
            # addressOffset is relative to the addressBlock baseAddress.
            re_el = _add(ab, "register")
            _add(re_el, "name", reg.name)
            _add(re_el, "addressOffset", f"0x{reg.abs_addr - block.base_addr:X}")
            _add(re_el, "size", str(module.data_width))
            _add(re_el, "access", register_access(reg))
            for fld in reg.fields:
                _add_field(re_el, fld)
    _add(memory_map, "addressUnitBits", "8")

    ET.indent(root, space="    ")
    body = ET.tostring(root, encoding="unicode")
    header = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<!--\n"
        f"  {BANNER_LINE}\n"
        f"  {LEGAL_LINE}\n"
        f"  {DO_NOT_EDIT}\n"
        f"  Description: {module.name}\n"
        f"  Bus: {bus_value}\n"
        "  IP-XACT 2014 component (1685-2014): memoryMap only; "
        "addressBlock baseAddress = IR BaseAddr, register addressOffset is relative.\n"
        "-->\n"
    )
    return header + body + "\n"
