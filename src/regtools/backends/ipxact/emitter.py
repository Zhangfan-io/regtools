"""Emit an IP-XACT 1685-2014 / 1685-2022 component XML from Module IR.

The component carries the memoryMap, model ports (matching the RTL module
ports), module parameters, and an RTL fileSet referencing the generated
Verilog file.  Defaults to IEEE 1685-2014 for backward compatibility.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace

from regtools.backends.rtl.emitter import (
    LogicPort,
    build_module_parameters,
    build_module_ports,
    verilog_filename,
    verilog_module_name,
)
from regtools.branding import BANNER_LINE, DO_NOT_EDIT, LEGAL_LINE
from regtools.models import AccessType, BusType, Field, Module, Register

IPXACT_NS_2014 = "http://www.accellera.org/XMLSchema/IPXACT/1685-2014"
IPXACT_NS_2022 = "http://www.accellera.org/XMLSchema/IPXACT/1685-2022"
IPXACT_NS = IPXACT_NS_2014
IPXACT_NAMESPACES: dict[str, str] = {
    "2014": IPXACT_NS_2014,
    "2022": IPXACT_NS_2022,
}
IPXACT_VERSIONS = ("2014", "2022")
DEFAULT_IPXACT_VERSION = "2014"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
SCHEMA_LOCATIONS: dict[str, str] = {
    version: f"{ns} {ns}/index.xsd"
    for version, ns in IPXACT_NAMESPACES.items()
}
SCHEMA_LOCATION = SCHEMA_LOCATIONS[DEFAULT_IPXACT_VERSION]

DEFAULT_VENDOR = "zhangfan.io"
DEFAULT_LIBRARY = "autointeg"
DEFAULT_VERSION = "1.0"
DEFAULT_MEMORY_MAP_NAME = "default_map"
DEFAULT_FILESET_NAME = "rtl"
DEFAULT_RTL_FILETYPE = "verilogSource"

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

_PORT_DIRECTION = {
    "input": "in",
    "output": "out",
    "inout": "inout",
}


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


def normalize_ipxact_version(version: str | int) -> str:
    """Validate and normalize a schema version (``2014`` or ``2022``)."""
    value = str(version).strip()
    if value not in IPXACT_NAMESPACES:
        raise ValueError(
            f"unsupported IP-XACT version: {version!r} (use 2014 or 2022)"
        )
    return value


def ipxact_namespace(version: str | int = DEFAULT_IPXACT_VERSION) -> str:
    """XML namespace for the requested IP-XACT schema version."""
    return IPXACT_NAMESPACES[normalize_ipxact_version(version)]


def schema_location(version: str | int = DEFAULT_IPXACT_VERSION) -> str:
    """``xsi:schemaLocation`` value for the requested schema version."""
    return SCHEMA_LOCATIONS[normalize_ipxact_version(version)]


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


def _q(tag: str, ns: str) -> str:
    return f"{{{ns}}}{tag}"


def _add(
    parent: ET.Element,
    tag: str,
    text: str | None = None,
    *,
    ns: str,
) -> ET.Element:
    el = ET.SubElement(parent, _q(tag, ns))
    if text is not None:
        el.text = text
    return el


def _add_field(
    parent: ET.Element, field: Field, *, ns: str, version: str
) -> None:
    access_type = field.access_type
    fe = _add(parent, "field", ns=ns)
    _add(fe, "name", field.name, ns=ns)
    _add(fe, "bitOffset", str(field.lsb), ns=ns)
    if version == "2022":
        # IEEE 1685-2022: bitWidth/volatile/resets come before access policy,
        # and access/modifiedWriteValue live in fieldAccessPolicies.
        _add(fe, "bitWidth", str(field.width), ns=ns)
        _add(
            fe,
            "volatile",
            "true" if access_type in IPXACT_VOLATILE else "false",
            ns=ns,
        )
        _add_resets(fe, field, ns=ns)
        policies = _add(fe, "fieldAccessPolicies", ns=ns)
        policy = _add(policies, "fieldAccessPolicy", ns=ns)
        _add(policy, "access", IPXACT_FIELD_ACCESS[access_type], ns=ns)
        if access_type in IPXACT_W1C:
            _add(policy, "modifiedWriteValue", "oneToClear", ns=ns)
        return

    _add_resets(fe, field, ns=ns)
    _add(fe, "bitWidth", str(field.width), ns=ns)
    _add(
        fe,
        "volatile",
        "true" if access_type in IPXACT_VOLATILE else "false",
        ns=ns,
    )
    _add(fe, "access", IPXACT_FIELD_ACCESS[access_type], ns=ns)
    if access_type in IPXACT_W1C:
        _add(fe, "modifiedWriteValue", "oneToClear", ns=ns)


def _add_resets(parent: ET.Element, field: Field, *, ns: str) -> None:
    resets = _add(parent, "resets", ns=ns)
    reset = _add(resets, "reset", ns=ns)
    _add(reset, "value", f"0x{_reset_value(field):X}", ns=ns)


def _add_memory_maps(
    root: ET.Element, module: Module, *, ns: str, version: str
) -> None:
    memory_maps = _add(root, "memoryMaps", ns=ns)
    memory_map = _add(memory_maps, "memoryMap", ns=ns)
    _add(memory_map, "name", DEFAULT_MEMORY_MAP_NAME, ns=ns)
    for block in _address_blocks(module):
        ab = _add(memory_map, "addressBlock", ns=ns)
        _add(ab, "name", block.name, ns=ns)
        _add(ab, "baseAddress", f"0x{block.base_addr:X}", ns=ns)
        _add(ab, "range", f"0x{block.range_bytes:X}", ns=ns)
        _add(ab, "width", str(module.data_width), ns=ns)
        _add(ab, "usage", "register", ns=ns)
        for reg in block.registers:
            # addressOffset is relative to the addressBlock baseAddress.
            re_el = _add(ab, "register", ns=ns)
            _add(re_el, "name", reg.name, ns=ns)
            _add(
                re_el,
                "addressOffset",
                f"0x{reg.abs_addr - block.base_addr:X}",
                ns=ns,
            )
            _add(re_el, "size", str(module.data_width), ns=ns)
            if version == "2022":
                # IEEE 1685-2022: register access moved into accessPolicies.
                policies = _add(re_el, "accessPolicies", ns=ns)
                policy = _add(policies, "accessPolicy", ns=ns)
                _add(policy, "access", register_access(reg), ns=ns)
            else:
                _add(re_el, "access", register_access(reg), ns=ns)
            for fld in reg.fields:
                _add_field(re_el, fld, ns=ns, version=version)
    _add(memory_map, "addressUnitBits", "8", ns=ns)


def _port_bounds(width: str) -> tuple[str, str] | None:
    """Parse an RTL width string (``"[AW:0]"``) into vector bounds."""
    width = (width or "").strip()
    if not width:
        return None
    if width.startswith("[") and width.endswith("]"):
        left, sep, right = width[1:-1].partition(":")
        if sep:
            return left.strip(), right.strip()
    raise ValueError(f"unsupported RTL port width: {width!r}")


def _add_port(parent: ET.Element, port: LogicPort, *, ns: str) -> None:
    try:
        direction = _PORT_DIRECTION[port.direction]
    except KeyError as exc:
        raise ValueError(
            f"unsupported port direction: {port.direction!r}"
        ) from exc
    pe = _add(parent, "port", ns=ns)
    _add(pe, "name", port.name, ns=ns)
    wire = _add(pe, "wire", ns=ns)
    _add(wire, "direction", direction, ns=ns)
    bounds = _port_bounds(port.width)
    if bounds is not None:
        vectors = _add(wire, "vectors", ns=ns)
        vector = _add(vectors, "vector", ns=ns)
        _add(vector, "left", bounds[0], ns=ns)
        _add(vector, "right", bounds[1], ns=ns)


def _add_model(root: ET.Element, module: Module, *, ns: str) -> None:
    model = _add(root, "model", ns=ns)
    ports = _add(model, "ports", ns=ns)
    for port in build_module_ports(module):
        _add_port(ports, port, ns=ns)


def _add_file_sets(root: ET.Element, module: Module, *, ns: str) -> None:
    file_sets = _add(root, "fileSets", ns=ns)
    file_set = _add(file_sets, "fileSet", ns=ns)
    _add(file_set, "name", DEFAULT_FILESET_NAME, ns=ns)
    file_el = _add(file_set, "file", ns=ns)
    _add(file_el, "name", verilog_filename(module), ns=ns)
    _add(file_el, "fileType", DEFAULT_RTL_FILETYPE, ns=ns)


def _add_parameters(root: ET.Element, module: Module, *, ns: str) -> None:
    parameters = _add(root, "parameters", ns=ns)
    for name, value in build_module_parameters(module):
        param = _add(parameters, "parameter", ns=ns)
        _add(param, "name", name, ns=ns)
        _add(param, "value", str(value), ns=ns)


def generate_ipxact(
    module: Module,
    vlnv: IpxactVlnv | None = None,
    version: str = DEFAULT_IPXACT_VERSION,
    *,
    bus: str | BusType | None = None,
    ipxact_version: str | None = None,
) -> str:
    """Generate ``{name}.xml`` — IP-XACT 1685-2014 or 1685-2022 component.

    VLNV defaults: vendor ``zhangfan.io``, library ``autointeg``, name equal to
    the generated RTL module name (``<name>_<bus>_rf``, e.g.
    ``access_kinds_apb_rf``, or ``access_kinds_axi4lite_rf`` with
    ``--bus axi4-lite``), version ``1.0``. One memoryMap ``default_map`` is emitted
    with one addressBlock per BaseAddr group; addressBlock baseAddress is the
    IR BaseAddr and register addressOffset is relative to that BaseAddr.

    The component also has ``model/ports`` identical to the RTL module ports
    (bus ports chosen from ``bus`` when given, else ``module.bus``; logic
    ports from the shared RTL builder), module ``parameters`` (``DW``/``AW``
    defaults as decimal strings), and one ``fileSets/fileSet`` named ``rtl``
    referencing the matching ``{name}_{bus}_rf.v`` RTL file.

    ``version`` selects ``2014`` (default) or ``2022``. ``ipxact_version`` is
    accepted as a keyword alias for CLI-style callers.

    Requires a validated Module (calls ``ensure_valid``).
    """
    from regtools.validate import ensure_valid

    module = ensure_valid(module)
    if ipxact_version is not None:
        if str(version) != DEFAULT_IPXACT_VERSION and str(version) != str(
            ipxact_version
        ):
            raise ValueError(
                "conflicting version and ipxact_version arguments: "
                f"{version!r} vs {ipxact_version!r}"
            )
        version = ipxact_version
    version = normalize_ipxact_version(version)
    ns = IPXACT_NAMESPACES[version]

    effective_bus = BusType.parse(bus if bus is not None else module.bus)
    io_module = replace(module, bus=effective_bus)

    vlnv = vlnv or IpxactVlnv()
    # Default VLNV name is the generated RTL module name so autointeg can match
    # the component to its RTL without overrides.
    vlnv_name = (
        vlnv.name if vlnv.name is not None else verilog_module_name(io_module)
    )

    ET.register_namespace("ipxact", ns)
    ET.register_namespace("xsi", XSI_NS)
    root = ET.Element(_q("component", ns))
    root.set(f"{{{XSI_NS}}}schemaLocation", SCHEMA_LOCATIONS[version])
    _add(root, "vendor", vlnv.vendor, ns=ns)
    _add(root, "library", vlnv.library, ns=ns)
    _add(root, "name", vlnv_name, ns=ns)
    _add(root, "version", vlnv.version, ns=ns)
    _add_memory_maps(root, module, ns=ns, version=version)
    _add_model(root, io_module, ns=ns)
    _add_file_sets(root, io_module, ns=ns)
    _add_parameters(root, io_module, ns=ns)

    ET.indent(root, space="    ")
    body = ET.tostring(root, encoding="unicode")
    header = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<!--\n"
        f"  {BANNER_LINE}\n"
        f"  {LEGAL_LINE}\n"
        f"  {DO_NOT_EDIT}\n"
        f"  Description: {module.name}\n"
        f"  Bus: {effective_bus.value}\n"
        f"  IP-XACT {version} component (1685-{version}): memoryMap + "
        "model ports + parameters + fileSets; addressBlock baseAddress = "
        "IR BaseAddr, register addressOffset is relative.\n"
        "-->\n"
    )
    return header + body + "\n"
