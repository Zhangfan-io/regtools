"""Tests for the IP-XACT 1685-2014 component (.xml) export backend."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from regtools.backends.ipxact import (
    DEFAULT_FILESET_NAME,
    DEFAULT_IPXACT_VERSION,
    DEFAULT_LIBRARY,
    DEFAULT_MEMORY_MAP_NAME,
    DEFAULT_VENDOR,
    DEFAULT_VERSION,
    IPXACT_FIELD_ACCESS,
    IPXACT_NAMESPACES,
    IPXACT_NS,
    IPXACT_NS_2014,
    IPXACT_NS_2022,
    IPXACT_VERSIONS,
    IPXACT_VOLATILE,
    IPXACT_W1C,
    IpxactVlnv,
    generate_ipxact,
    ipxact_filename,
    ipxact_namespace,
    normalize_ipxact_version,
    register_access,
    schema_location,
)
from regtools.branding import AUTHOR, BANNER_LINE, DO_NOT_EDIT, LEGAL_LINE, REPO_URL
from regtools.cli import main
from regtools.load import load_module
from regtools.models import (
    AccessType,
    BusType,
    Field,
    Module,
    Register,
    access_type_to_pair,
)
from regtools.validate import ValidationError

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
GOLDEN = ROOT / "tests" / "golden"

NS = {"ipxact": IPXACT_NS}
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"


def _run_cli(argv: list[str]) -> None:
    try:
        main(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        if code != 0:
            raise AssertionError(f"cli exited {code}: {argv}") from exc


def _field(
    name: str,
    msb: int,
    lsb: int,
    access: AccessType,
    reset: str = "0",
) -> Field:
    sw, hw = access_type_to_pair(access)
    return Field(
        name=name,
        msb=msb,
        lsb=lsb,
        width=msb - lsb + 1,
        sw_access=sw,
        hw_access=hw,
        reset=reset,
    )


def _module(*registers: Register, name: str = "demo") -> Module:
    return Module(
        name=name,
        bus=BusType.APB,
        registers=list(registers),
        data_width=32,
        addr_width=12,
    )


def _access_kinds():
    path = EXAMPLES / "access_kinds.ir.json"
    if not path.is_file():
        pytest.skip("examples missing")
    return load_module(path)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(el: ET.Element, tag: str) -> str:
    child = el.find(f"ipxact:{tag}", NS)
    assert child is not None, f"missing child {tag}"
    return child.text or ""


def _child_tags(el: ET.Element) -> list[str]:
    return [_local(c.tag) for c in list(el)]


def _child_tags_ns(el: ET.Element, ns: str) -> list[str]:
    return [c.tag.rsplit("}", 1)[-1] for c in list(el)]


def _text_ns(el: ET.Element, tag: str, ns: str) -> str:
    child = el.find(f"{{{ns}}}{tag}")
    assert child is not None, f"missing child {tag}"
    return child.text or ""


def _xml_ports(root: ET.Element, version: str = "2014") -> list[tuple[str, str, str]]:
    """(name, input/output, '[left:right]' or '') from model/ports."""
    ns = IPXACT_NAMESPACES[version]
    out: list[tuple[str, str, str]] = []
    for port in root.findall(f"{{{ns}}}model/{{{ns}}}ports/{{{ns}}}port"):
        name = _text_ns(port, "name", ns)
        wire = port.find(f"{{{ns}}}wire")
        assert wire is not None
        direction = _text_ns(wire, "direction", ns)
        assert direction in ("in", "out")
        vector = wire.find(f"{{{ns}}}vectors/{{{ns}}}vector")
        if vector is None:
            width = ""
        else:
            left = _text_ns(vector, "left", ns)
            right = _text_ns(vector, "right", ns)
            width = f"[{left}:{right}]"
        out.append(
            (name, "input" if direction == "in" else "output", width)
        )
    return out


def _rtl_ports(verilog: str) -> list[tuple[str, str, str]]:
    """Parse ANSI module port list into (name, input/output, '[left:right]')."""
    m = re.search(
        r"\bmodule\s+\w+\s*#\s*\(.*?\)\s*\(\s*\n(.*?)\n\s*\);",
        verilog,
        re.S,
    )
    assert m is not None, "module header not found"
    ports: list[tuple[str, str, str]] = []
    for raw in m.group(1).splitlines():
        code = raw.split("//", 1)[0].strip()
        if not code:
            continue
        pm = re.match(
            r"(input|output)\s+(?:wire|reg)\s*(\[[^\]]+\])?\s*(\w+)\s*,?$",
            code,
        )
        assert pm is not None, f"cannot parse RTL port line: {raw!r}"
        direction, width, name = pm.groups()
        ports.append((name, direction, width or ""))
    return ports


def _xml_parameters(root: ET.Element, version: str = "2014") -> dict[str, str]:
    ns = IPXACT_NAMESPACES[version]
    return {
        _text_ns(p, "name", ns): _text_ns(p, "value", ns)
        for p in root.findall(f"{{{ns}}}parameters/{{{ns}}}parameter")
    }


def _xml_filesets(
    root: ET.Element, version: str = "2014"
) -> list[tuple[str, list[tuple[str, str]]]]:
    ns = IPXACT_NAMESPACES[version]
    result = []
    for fs in root.findall(f"{{{ns}}}fileSets/{{{ns}}}fileSet"):
        name = _text_ns(fs, "name", ns)
        files = [
            (_text_ns(f, "name", ns), _text_ns(f, "fileType", ns))
            for f in fs.findall(f"{{{ns}}}file")
        ]
        result.append((name, files))
    return result


def _width_bits(width: str, params: dict[str, int]) -> int:
    if not width:
        return 1
    left, right = width[1:-1].split(":", 1)

    def bound(token: str) -> int:
        return params[token] if token in params else int(token)

    return abs(bound(left) - bound(right)) + 1


def _field_info(field: ET.Element) -> dict[str, object]:
    tag_names = _child_tags(field)
    assert tag_names[:6] == [
        "name",
        "bitOffset",
        "resets",
        "bitWidth",
        "volatile",
        "access",
    ]
    assert tag_names[6:] in ([], ["modifiedWriteValue"])
    vol_text = _text(field, "volatile")
    assert vol_text in ("true", "false")
    return {
        "bitOffset": int(_text(field, "bitOffset")),
        "bitWidth": int(_text(field, "bitWidth")),
        "volatile": vol_text == "true",
        "access": _text(field, "access"),
        "reset": field.findtext(
            "ipxact:resets/ipxact:reset/ipxact:value", namespaces=NS
        ),
        "modifiedWriteValue": field.findtext(
            "ipxact:modifiedWriteValue", namespaces=NS
        ),
    }


def _register_info(reg: ET.Element) -> dict[str, object]:
    tag_names = _child_tags(reg)
    assert tag_names[:4] == ["name", "addressOffset", "size", "access"]
    assert all(t == "field" for t in tag_names[4:])
    fields = {
        _text(f, "name"): _field_info(f)
        for f in reg.findall("ipxact:field", NS)
    }
    return {
        "name": _text(reg, "name"),
        "addressOffset": _text(reg, "addressOffset"),
        "size": int(_text(reg, "size")),
        "access": _text(reg, "access"),
        "fields": fields,
    }


def test_ipxact_mapping_constants_and_register_access_rules() -> None:
    assert DEFAULT_VENDOR == "zhangfan.io"
    assert DEFAULT_LIBRARY == "autointeg"
    assert DEFAULT_VERSION == "1.0"
    assert DEFAULT_MEMORY_MAP_NAME == "default_map"
    assert IpxactVlnv() == IpxactVlnv(
        vendor="zhangfan.io", library="autointeg", name=None, version="1.0"
    )
    assert set(IPXACT_FIELD_ACCESS) == set(AccessType)
    assert IPXACT_FIELD_ACCESS == {
        AccessType.RF_RW: "read-write",
        AccessType.RF_WO: "write-only",
        AccessType.RF_W1C: "read-write",
        AccessType.RF_PULSE: "write-only",
        AccessType.RF_STICKY: "read-write",
        AccessType.EXT_STATUS: "read-only",
        AccessType.EXT_WT: "read-write",
    }
    assert IPXACT_VOLATILE == frozenset(
        {
            AccessType.RF_PULSE,
            AccessType.RF_STICKY,
            AccessType.EXT_STATUS,
            AccessType.EXT_WT,
        }
    )
    assert IPXACT_W1C == frozenset({AccessType.RF_W1C, AccessType.RF_STICKY})

    ro = Register(
        name="RO",
        base_addr=0,
        offset=0,
        fields=[_field("A", 0, 0, AccessType.EXT_STATUS)],
    )
    wo = Register(
        name="WO",
        base_addr=0,
        offset=4,
        fields=[
            _field("A", 1, 1, AccessType.RF_WO),
            _field("B", 0, 0, AccessType.RF_PULSE),
        ],
    )
    rw = Register(
        name="RW",
        base_addr=0,
        offset=8,
        fields=[_field("A", 0, 0, AccessType.RF_W1C)],
    )
    assert register_access(ro) == "read-only"
    assert register_access(wo) == "write-only"
    assert register_access(rw) == "read-write"


def test_access_kinds_ipxact_structure_vlnv_and_fields() -> None:
    mod = _access_kinds()
    assert ipxact_filename(mod) == "access_kinds.xml"
    text = generate_ipxact(mod)

    assert text.startswith('<?xml version="1.0" encoding="UTF-8"?>\n<!--\n')
    for needle in (
        BANNER_LINE,
        LEGAL_LINE,
        DO_NOT_EDIT,
        "regtools v1.1.0",
        REPO_URL,
        AUTHOR,
        "Copyright (c) 2026 zhangfan",
        "SPDX-License-Identifier: MIT",
        "do not edit",
    ):
        assert needle in text
    assert 'xmlns:ipxact="http://www.accellera.org/XMLSchema/IPXACT/1685-2014"' in text
    assert 'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"' in text
    assert "\t" not in text
    assert text.endswith("</ipxact:component>\n")

    root = ET.fromstring(text)
    assert root.tag == f"{{{IPXACT_NS}}}component"
    assert (
        root.attrib[f"{{{XSI_NS}}}schemaLocation"]
        == f"{IPXACT_NS} {IPXACT_NS}/index.xsd"
    )
    assert _child_tags(root) == [
        "vendor",
        "library",
        "name",
        "version",
        "memoryMaps",
        "model",
        "fileSets",
        "parameters",
    ]
    assert _text(root, "vendor") == "zhangfan.io"
    assert _text(root, "library") == "autointeg"
    # Default VLNV name matches the generated RTL module name (APB by default).
    assert _text(root, "name") == "access_kinds_apb_rf"
    assert _text(root, "version") == "1.0"

    # Full component: memoryMap + model ports + fileSets + parameters; no
    # busInterfaces/channels/addressSpaces (not emitted by regtools).
    for absent in (
        "busInterfaces",
        "indirectInterfaces",
        "channels",
        "addressSpaces",
    ):
        assert root.find(f".//ipxact:{absent}", NS) is None
    assert root.find("ipxact:model/ipxact:ports", NS) is not None
    assert root.find("ipxact:fileSets/ipxact:fileSet", NS) is not None
    assert root.find("ipxact:parameters/ipxact:parameter", NS) is not None

    memory_maps = root.find("ipxact:memoryMaps", NS)
    assert memory_maps is not None
    maps = memory_maps.findall("ipxact:memoryMap", NS)
    assert len(maps) == 1
    memory_map = maps[0]
    assert _text(memory_map, "name") == "default_map"
    assert _text(memory_map, "addressUnitBits") == "8"

    blocks = memory_map.findall("ipxact:addressBlock", NS)
    assert len(blocks) == 1
    ab = blocks[0]
    assert _child_tags(ab)[:5] == [
        "name",
        "baseAddress",
        "range",
        "width",
        "usage",
    ]
    assert _text(ab, "name") == "access_kinds_regs"
    assert _text(ab, "baseAddress") == "0x10000"
    assert _text(ab, "range") == "0x20"  # max(offset+4)=0x14 -> next pow2 0x20
    assert _text(ab, "width") == "32"
    assert _text(ab, "usage") == "register"

    regs = ab.findall("ipxact:register", NS)
    assert [_text(r, "name") for r in regs] == [
        "CTRL",
        "IRQ",
        "PULSE",
        "STATUS",
        "WT",
    ]
    info = {_text(r, "name"): _register_info(r) for r in regs}
    assert info == {
        "CTRL": {
            "name": "CTRL",
            "addressOffset": "0x0",
            "size": 32,
            "access": "read-write",
            "fields": {
                "WO": {
                    "bitOffset": 16,
                    "bitWidth": 2,
                    "volatile": False,
                    "access": "write-only",
                    "reset": "0x0",
                    "modifiedWriteValue": None,
                },
                "EN": {
                    "bitOffset": 0,
                    "bitWidth": 1,
                    "volatile": False,
                    "access": "read-write",
                    "reset": "0x0",
                    "modifiedWriteValue": None,
                },
            },
        },
        "IRQ": {
            "name": "IRQ",
            "addressOffset": "0x4",
            "size": 32,
            "access": "read-write",
            "fields": {
                "STICKY": {
                    "bitOffset": 8,
                    "bitWidth": 1,
                    "volatile": True,
                    "access": "read-write",
                    "reset": "0x0",
                    "modifiedWriteValue": "oneToClear",
                },
                "FLAG": {
                    "bitOffset": 0,
                    "bitWidth": 1,
                    "volatile": False,
                    "access": "read-write",
                    "reset": "0x0",
                    "modifiedWriteValue": "oneToClear",
                },
            },
        },
        "PULSE": {
            "name": "PULSE",
            "addressOffset": "0x8",
            "size": 32,
            "access": "write-only",
            "fields": {
                "GO": {
                    "bitOffset": 0,
                    "bitWidth": 1,
                    "volatile": True,
                    "access": "write-only",
                    "reset": "0x0",
                    "modifiedWriteValue": None,
                },
            },
        },
        "STATUS": {
            "name": "STATUS",
            "addressOffset": "0xC",
            "size": 32,
            "access": "read-only",
            "fields": {
                "BUSY": {
                    "bitOffset": 0,
                    "bitWidth": 1,
                    "volatile": True,
                    "access": "read-only",
                    "reset": "0x0",
                    "modifiedWriteValue": None,
                },
            },
        },
        "WT": {
            "name": "WT",
            "addressOffset": "0x10",
            "size": 32,
            "access": "read-write",
            "fields": {
                "DATA": {
                    "bitOffset": 0,
                    "bitWidth": 8,
                    "volatile": True,
                    "access": "read-write",
                    "reset": "0x0",
                    "modifiedWriteValue": None,
                },
            },
        },
    }


def test_ipxact_multi_base_blocks_offsets_ranges_and_resets() -> None:
    mod = _module(
        Register(
            name="R0",
            base_addr=0x40000000,
            offset=0x10,
            fields=[_field("MODE", 7, 4, AccessType.RF_RW, "A")],
        ),
        Register(
            name="R1",
            base_addr=0x40001000,
            offset=0x04,
            fields=[_field("GO", 7, 0, AccessType.RF_WO, "5A")],
        ),
        name="multi",
    )
    root = ET.fromstring(generate_ipxact(mod))
    memory_map = root.find("ipxact:memoryMaps/ipxact:memoryMap", NS)
    assert memory_map is not None
    assert _text(memory_map, "name") == "default_map"
    blocks = memory_map.findall("ipxact:addressBlock", NS)
    assert len(blocks) == 2

    b0, b1 = blocks
    assert _text(b0, "name") == "multi_regs_40000000"
    assert _text(b0, "baseAddress") == "0x40000000"
    assert _text(b0, "range") == "0x20"  # offset 0x10 + 4 = 0x14 -> 0x20
    assert _text(b1, "name") == "multi_regs_40001000"
    assert _text(b1, "baseAddress") == "0x40001000"
    assert _text(b1, "range") == "0x8"  # offset 0x4 + 4 = 0x8 -> 0x8

    r0 = _register_info(b0.find("ipxact:register", NS))
    assert r0 == {
        "name": "R0",
        "addressOffset": "0x10",
        "size": 32,
        "access": "read-write",
        "fields": {
            "MODE": {
                "bitOffset": 4,
                "bitWidth": 4,
                "volatile": False,
                "access": "read-write",
                "reset": "0xA",
                "modifiedWriteValue": None,
            }
        },
    }
    r1 = _register_info(b1.find("ipxact:register", NS))
    assert r1 == {
        "name": "R1",
        "addressOffset": "0x4",
        "size": 32,
        "access": "write-only",
        "fields": {
            "GO": {
                "bitOffset": 0,
                "bitWidth": 8,
                "volatile": False,
                "access": "write-only",
                "reset": "0x5A",
                "modifiedWriteValue": None,
            }
        },
    }


def test_sramc_excel_example_ipxact_smoke() -> None:
    xlsx = EXAMPLES / "SRAMC_registers.xlsx"
    if not xlsx.is_file():
        pytest.skip("examples missing")
    mod = load_module(xlsx, module_name="sramc")
    root = ET.fromstring(generate_ipxact(mod))
    ab = root.find("ipxact:memoryMaps/ipxact:memoryMap/ipxact:addressBlock", NS)
    assert ab is not None
    assert _text(ab, "name") == "sramc_regs"
    assert _text(ab, "baseAddress") == "0x40052400"
    assert _text(ab, "range") == "0x80"  # max offset 0x54 + 4 = 0x58 -> 0x80
    regs = ab.findall("ipxact:register", NS)
    assert len(regs) == 14
    assert [( _text(r, "name"), _text(r, "addressOffset")) for r in regs[:2] ] == [
        ("RAMCFG_M4CR", "0x0"),
        ("RAMCFG_M4IER", "0x4"),
    ]


def test_ipxact_vlnv_override_api() -> None:
    mod = _access_kinds()
    vlnv = IpxactVlnv(
        vendor="acme", library="mylib", name="custom_regs", version="2.1"
    )
    root = ET.fromstring(generate_ipxact(mod, vlnv))
    assert _text(root, "vendor") == "acme"
    assert _text(root, "library") == "mylib"
    assert _text(root, "name") == "custom_regs"
    assert _text(root, "version") == "2.1"


def test_generate_ipxact_rejects_invalid_module() -> None:
    bad = _module(
        Register(
            name="R0",
            base_addr=0,
            offset=0,
            fields=[
                _field("A", 0, 0, AccessType.RF_RW),
                _field("B", 0, 0, AccessType.RF_RW),
            ],
        )
    )
    with pytest.raises(ValidationError):
        generate_ipxact(bad)


def test_cli_emit_ipxact_only_with_vlnv_override(tmp_path: Path) -> None:
    ir = EXAMPLES / "access_kinds.ir.json"
    if not ir.is_file():
        pytest.skip("examples missing")
    out = tmp_path / "out"
    _run_cli(
        [
            "generate",
            str(ir),
            "--out",
            str(out),
            "--emit",
            "ipxact",
            "--ipxact-vendor",
            "acme",
            "--ipxact-library",
            "mylib",
            "--ipxact-name",
            "myregs",
            "--ipxact-vlnv-version",
            "2.0",
        ]
    )
    folder = out / "access_kinds"
    assert sorted(p.name for p in folder.iterdir()) == ["access_kinds.xml"]
    root = ET.fromstring((folder / "access_kinds.xml").read_text(encoding="utf-8"))
    assert _text(root, "vendor") == "acme"
    assert _text(root, "library") == "mylib"
    assert _text(root, "name") == "myregs"
    assert _text(root, "version") == "2.0"


def test_cli_default_generate_excludes_systemrdl_and_ipxact(tmp_path: Path) -> None:
    ir = EXAMPLES / "access_kinds.ir.json"
    if not ir.is_file():
        pytest.skip("examples missing")
    out = tmp_path / "out"
    _run_cli(["generate", str(ir), "--out", str(out)])
    names = sorted(p.name for p in (out / "access_kinds").iterdir())
    assert names == [
        "access_kinds_ahb_rf.v",
        "access_kinds_apb_rf.v",
        "access_kinds_ral_pkg.sv",
        "access_kinds_regs.h",
        "access_kinds_rf.vh",
    ]
    assert not any(n.endswith((".rdl", ".xml")) for n in names)


def test_cli_check_with_explicit_ipxact_golden() -> None:
    ir = EXAMPLES / "access_kinds.ir.json"
    if not ir.is_file():
        pytest.skip("examples missing")
    gold = GOLDEN / "access_kinds"
    if not (gold / "access_kinds.xml").is_file():
        pytest.skip("ipxact golden missing")
    _run_cli(
        [
            "check",
            str(ir),
            "--golden",
            str(gold),
            "--emit",
            "ipxact",
        ]
    )


_BUS_PORT_SPECS: dict[str, dict[str, tuple[str, int]]] = {
    "apb": {
        "pclk": ("in", 1),
        "prstn": ("in", 1),
        "paddr": ("in", 12),
        "psel": ("in", 1),
        "penable": ("in", 1),
        "pwrite": ("in", 1),
        "pwdata": ("in", 32),
        "pstrb": ("in", 4),
        "pready": ("out", 1),
        "pslverr": ("out", 1),
        "prdata": ("out", 32),
    },
    "ahb": {
        "hclk": ("in", 1),
        "hrstn": ("in", 1),
        "hsel": ("in", 1),
        "haddr": ("in", 12),
        "hwdata": ("in", 32),
        "hburst": ("in", 3),
        "hsize": ("in", 3),
        "htrans": ("in", 2),
        "hwrite": ("in", 1),
        "hreadyin": ("in", 1),
        "hreadyout": ("out", 1),
        "hresp": ("out", 2),
        "hrdata": ("out", 32),
    },
    "axi4lite": {
        "aclk": ("in", 1),
        "aresetn": ("in", 1),
        "awaddr": ("in", 12),
        "awvalid": ("in", 1),
        "awready": ("out", 1),
        "wdata": ("in", 32),
        "wstrb": ("in", 4),
        "wvalid": ("in", 1),
        "wready": ("out", 1),
        "bresp": ("out", 2),
        "bvalid": ("out", 1),
        "bready": ("in", 1),
        "araddr": ("in", 12),
        "arvalid": ("in", 1),
        "arready": ("out", 1),
        "rdata": ("out", 32),
        "rresp": ("out", 2),
        "rvalid": ("out", 1),
        "rready": ("in", 1),
    },
}

_ACCESS_KINDS_LOGIC_PORTS: dict[str, tuple[str, int]] = {
    "ctrl_wo": ("out", 2),
    "ctrl_en": ("out", 1),
    "irq_sticky_set": ("in", 1),
    "irq_sticky": ("out", 1),
    "irq_flag": ("out", 1),
    "pulse_go": ("out", 1),
    "status_busy": ("in", 1),
    "wt_sel": ("out", 1),
    "wt_wen": ("out", 1),
    "wt_data_wrdata": ("out", 8),
    "wt_data": ("in", 8),
}


@pytest.mark.parametrize(
    "bus_arg,bus_key,rtl_file",
    [
        ("apb", "apb", "access_kinds_apb_rf.v"),
        ("ahb", "ahb", "access_kinds_ahb_rf.v"),
        ("axi4-lite", "axi4lite", "access_kinds_axi4lite_rf.v"),
    ],
)
def test_component_ports_match_generated_rtl_for_each_bus(
    tmp_path: Path, bus_arg: str, bus_key: str, rtl_file: str
) -> None:
    ir = EXAMPLES / "access_kinds.ir.json"
    if not ir.is_file():
        pytest.skip("examples missing")
    out = tmp_path / "out"
    _run_cli(
        [
            "generate",
            str(ir),
            "--out",
            str(out),
            "--emit",
            "rtl,ipxact",
            "--bus",
            bus_arg,
        ]
    )
    folder = out / "access_kinds"
    rtl_path = folder / rtl_file
    xml_path = folder / "access_kinds.xml"
    assert rtl_path.is_file()
    assert xml_path.is_file()
    assert sorted(p.name for p in folder.glob("*.v")) == [rtl_file]

    root = ET.fromstring(xml_path.read_text(encoding="utf-8"))
    # Default VLNV name equals the generated RTL module name for the bus.
    assert _text(root, "name") == rtl_file.removesuffix(".v")
    rtl_ports = _rtl_ports(rtl_path.read_text(encoding="utf-8"))
    xml_ports = _xml_ports(root)
    # Exact port list match: order, names, directions and symbolic widths.
    assert xml_ports == rtl_ports

    params_text = _xml_parameters(root)
    assert params_text == {"DW": "31", "AW": "11"}
    assert all(value.isdecimal() for value in params_text.values())
    params = {k: int(v) for k, v in params_text.items()}

    by_name = {name: (direction, width) for name, direction, width in xml_ports}
    # Bus ports match the requested --bus (and AXI4-Lite override is honored).
    expected_bus = _BUS_PORT_SPECS[bus_key]
    for name, (expected_dir, expected_bits) in expected_bus.items():
        direction, width = by_name[name]
        assert direction == ("input" if expected_dir == "in" else "output")
        assert _width_bits(width, params) == expected_bits
    # Logic ports match the RTL backend (RW/WO/sticky/EXT_STATUS/EXT_WT).
    for name, (expected_dir, expected_bits) in _ACCESS_KINDS_LOGIC_PORTS.items():
        direction, width = by_name[name]
        assert direction == ("input" if expected_dir == "in" else "output")
        assert _width_bits(width, params) == expected_bits
    # Scalars have no vectors; vectors carry left/right bounds only.
    for port in root.findall("ipxact:model/ipxact:ports/ipxact:port", NS):
        wire = port.find("ipxact:wire", NS)
        assert wire is not None
        vectors = wire.findall("ipxact:vectors/ipxact:vector", NS)
        assert len(vectors) <= 1
        if vectors:
            assert vectors[0].find("ipxact:left", NS) is not None
            assert vectors[0].find("ipxact:right", NS) is not None

    assert _xml_filesets(root) == [
        (DEFAULT_FILESET_NAME, [(rtl_file, "verilogSource")])
    ]
    for _, files in _xml_filesets(root):
        assert all((folder / fname).is_file() for fname, _ in files)


def test_component_default_fileset_and_parameters(tmp_path: Path) -> None:
    ir = EXAMPLES / "access_kinds.ir.json"
    if not ir.is_file():
        pytest.skip("examples missing")
    out = tmp_path / "out"
    _run_cli(["generate", str(ir), "--out", str(out), "--emit", "rtl,ipxact"])
    folder = out / "access_kinds"
    rtl_names = {p.name for p in folder.glob("*.v")}
    assert rtl_names == {"access_kinds_apb_rf.v", "access_kinds_ahb_rf.v"}
    root = ET.fromstring((folder / "access_kinds.xml").read_text(encoding="utf-8"))
    assert _text(root, "name") == "access_kinds_apb_rf"
    assert _xml_ports(root) == _rtl_ports(
        (folder / "access_kinds_apb_rf.v").read_text(encoding="utf-8")
    )
    filesets = _xml_filesets(root)
    assert filesets == [
        (DEFAULT_FILESET_NAME, [("access_kinds_apb_rf.v", "verilogSource")])
    ]
    assert all(fname in rtl_names for _, files in filesets for fname, _ in files)
    assert _xml_parameters(root) == {"DW": "31", "AW": "11"}


def test_generate_ipxact_bus_override_api_and_parameters() -> None:
    mod = _access_kinds()
    root = ET.fromstring(generate_ipxact(mod, bus="axi4-lite"))
    assert _text(root, "name") == "access_kinds_axi4lite_rf"
    assert _xml_filesets(root) == [
        (DEFAULT_FILESET_NAME, [("access_kinds_axi4lite_rf.v", "verilogSource")])
    ]
    root_ahb = ET.fromstring(generate_ipxact(mod, bus="ahb"))
    assert _text(root_ahb, "name") == "access_kinds_ahb_rf"
    assert _xml_filesets(root_ahb) == [
        (DEFAULT_FILESET_NAME, [("access_kinds_ahb_rf.v", "verilogSource")])
    ]
    names = [name for name, _, _ in _xml_ports(root)]
    assert names[0] == "aclk"
    assert "pclk" not in names

    addr16 = _module(
        Register(
            name="R0",
            base_addr=0x1000,
            offset=0,
            fields=[_field("EN", 0, 0, AccessType.RF_RW)],
        ),
        name="addr16",
    )
    addr16.addr_width = 16
    root16 = ET.fromstring(generate_ipxact(addr16))
    assert _xml_parameters(root16) == {"DW": "31", "AW": "15"}
    assert all(v.isdecimal() for v in _xml_parameters(root16).values())
    by_name = {name: width for name, _, width in _xml_ports(root16)}
    assert by_name["paddr"] == "[AW:0]"
    assert by_name["pwdata"] == "[DW:0]"
    assert _width_bits(by_name["paddr"], {"AW": 15}) == 16


def test_ipxact_2022_namespace_and_schema_structure() -> None:
    mod = _access_kinds()
    text = generate_ipxact(mod, version="2022")
    ns = IPXACT_NS_2022
    assert ns == "http://www.accellera.org/XMLSchema/IPXACT/1685-2022"
    assert f'xmlns:ipxact="{ns}"' in text
    assert (
        f'xsi:schemaLocation="{ns} {ns}/index.xsd"' in text
    )
    assert "IP-XACT 2022 component (1685-2022)" in text
    assert "\t" not in text
    assert text.endswith("</ipxact:component>\n")

    root = ET.fromstring(text)
    assert root.tag == f"{{{ns}}}component"
    assert _child_tags_ns(root, ns) == [
        "vendor",
        "library",
        "name",
        "version",
        "memoryMaps",
        "model",
        "fileSets",
        "parameters",
    ]
    assert _text_ns(root, "vendor", ns) == "zhangfan.io"
    assert _text_ns(root, "library", ns) == "autointeg"
    assert _text_ns(root, "name", ns) == "access_kinds_apb_rf"
    assert _text_ns(root, "version", ns) == "1.0"
    assert _xml_parameters(root, "2022") == {"DW": "31", "AW": "11"}
    assert _xml_filesets(root, "2022") == [
        (DEFAULT_FILESET_NAME, [("access_kinds_apb_rf.v", "verilogSource")])
    ]

    # memoryMap semantics/addresses are unchanged from 2014.
    ab = root.find(f"{{{ns}}}memoryMaps/{{{ns}}}memoryMap/{{{ns}}}addressBlock")
    assert ab is not None
    assert _text_ns(ab, "name", ns) == "access_kinds_regs"
    assert _text_ns(ab, "baseAddress", ns) == "0x10000"
    assert _text_ns(ab, "range", ns) == "0x20"
    assert _text_ns(ab, "width", ns) == "32"
    assert _text_ns(ab, "usage", ns) == "register"
    regs = {
        _text_ns(r, "name", ns): r
        for r in ab.findall(f"{{{ns}}}register")
    }
    assert list(regs) == ["CTRL", "IRQ", "PULSE", "STATUS", "WT"]
    ctrl = regs["CTRL"]
    assert _child_tags_ns(ctrl, ns) == [
        "name",
        "addressOffset",
        "size",
        "accessPolicies",
        "field",
        "field",
    ]
    assert _text_ns(ctrl, "addressOffset", ns) == "0x0"
    ctrl_access = ctrl.find(
        f"{{{ns}}}accessPolicies/{{{ns}}}accessPolicy/{{{ns}}}access"
    )
    assert ctrl_access is not None and ctrl_access.text == "read-write"

    # 2022 register access is carried in accessPolicies, and field order is
    # bitOffset -> bitWidth -> volatile -> resets -> fieldAccessPolicies.
    assert _child_tags_ns(regs["STATUS"], ns)[:4] == [
        "name",
        "addressOffset",
        "size",
        "accessPolicies",
    ]
    status_access = regs["STATUS"].find(
        f"{{{ns}}}accessPolicies/{{{ns}}}accessPolicy/{{{ns}}}access"
    )
    assert status_access is not None and status_access.text == "read-only"

    irq = regs["IRQ"]
    sticky = irq.findall(f"{{{ns}}}field")[0]
    assert _child_tags_ns(sticky, ns) == [
        "name",
        "bitOffset",
        "bitWidth",
        "volatile",
        "resets",
        "fieldAccessPolicies",
    ]
    assert _text_ns(sticky, "name", ns) == "STICKY"
    assert _text_ns(sticky, "bitOffset", ns) == "8"
    assert _text_ns(sticky, "bitWidth", ns) == "1"
    assert _text_ns(sticky, "volatile", ns) == "true"
    assert sticky.findtext(
        f"{{{ns}}}resets/{{{ns}}}reset/{{{ns}}}value"
    ) == "0x0"
    policy = sticky.find(
        f"{{{ns}}}fieldAccessPolicies/{{{ns}}}fieldAccessPolicy"
    )
    assert policy is not None
    assert _child_tags_ns(policy, ns) == ["access", "modifiedWriteValue"]
    assert _text_ns(policy, "access", ns) == "read-write"
    assert _text_ns(policy, "modifiedWriteValue", ns) == "oneToClear"

    # 2022 still uses the same ports/parameters/fileSets component content.
    assert _xml_ports(root, "2022") == _xml_ports(
        ET.fromstring(generate_ipxact(mod))
    )


def test_cli_ipxact_2022_generate_and_check(tmp_path: Path) -> None:
    ir = EXAMPLES / "access_kinds.ir.json"
    if not ir.is_file():
        pytest.skip("examples missing")
    out = tmp_path / "out"
    _run_cli(
        [
            "generate",
            str(ir),
            "--out",
            str(out),
            "--emit",
            "ipxact",
            "--ipxact-version",
            "2022",
            "--ipxact-vendor",
            "acme",
            "--ipxact-vlnv-version",
            "2.5",
        ]
    )
    folder = out / "access_kinds"
    assert sorted(p.name for p in folder.iterdir()) == ["access_kinds.xml"]
    text = (folder / "access_kinds.xml").read_text(encoding="utf-8")
    assert f'xmlns:ipxact="{IPXACT_NS_2022}"' in text
    root = ET.fromstring(text)
    assert _text_ns(root, "vendor", IPXACT_NS_2022) == "acme"
    assert _text_ns(root, "version", IPXACT_NS_2022) == "2.5"
    _run_cli(
        [
            "check",
            str(ir),
            "--golden",
            str(folder),
            "--emit",
            "ipxact",
            "--ipxact-version",
            "2022",
            "--ipxact-vendor",
            "acme",
            "--ipxact-vlnv-version",
            "2.5",
        ]
    )


@pytest.mark.parametrize("command", ["generate", "check"])
def test_cli_invalid_ipxact_version_exits_2(
    tmp_path: Path, command: str
) -> None:
    ir = EXAMPLES / "access_kinds.ir.json"
    if not ir.is_file():
        pytest.skip("examples missing")
    if command == "generate":
        argv = [
            "generate",
            str(ir),
            "--out",
            str(tmp_path / "out"),
            "--emit",
            "ipxact",
            "--ipxact-version",
            "2013",
        ]
    else:
        argv = [
            "check",
            str(ir),
            "--golden",
            str(GOLDEN / "access_kinds"),
            "--emit",
            "ipxact",
            "--ipxact-version",
            "2021",
        ]
    with pytest.raises(SystemExit) as exc:
        main(argv)
    assert exc.value.code == 2


def test_ipxact_default_version_is_2014_and_deterministic() -> None:
    mod = _access_kinds()
    assert DEFAULT_IPXACT_VERSION == "2014"
    assert IPXACT_VERSIONS == ("2014", "2022")
    assert IPXACT_NS == IPXACT_NS_2014
    assert normalize_ipxact_version("2014") == "2014"
    assert normalize_ipxact_version(2022) == "2022"
    assert ipxact_namespace() == IPXACT_NS_2014
    assert ipxact_namespace("2022") == IPXACT_NS_2022
    assert schema_location("2014") == f"{IPXACT_NS_2014} {IPXACT_NS_2014}/index.xsd"
    assert schema_location("2022") == f"{IPXACT_NS_2022} {IPXACT_NS_2022}/index.xsd"
    default = generate_ipxact(mod)
    assert default == generate_ipxact(mod)
    assert default == generate_ipxact(mod, version="2014")
    assert default == generate_ipxact(mod, ipxact_version="2014")
    assert 'xmlns:ipxact="http://www.accellera.org/XMLSchema/IPXACT/1685-2014"' in default
    assert 'xmlns:ipxact="http://www.accellera.org/XMLSchema/IPXACT/1685-2022"' not in default
    assert generate_ipxact(mod, version="2022") == generate_ipxact(
        mod, ipxact_version="2022"
    )
    with pytest.raises(ValueError):
        generate_ipxact(mod, version="2013")


@pytest.mark.parametrize("version", ["2014", "2022"])
def test_multiblock_workbook_each_block_has_full_component(
    tmp_path: Path, version: str
) -> None:
    xlsx = EXAMPLES / "soc_multiblock.xlsx"
    if not xlsx.is_file():
        pytest.skip("examples missing")
    out = tmp_path / f"out-{version}"
    _run_cli(
        [
            "generate",
            str(xlsx),
            "--out",
            str(out),
            "--emit",
            "rtl,ipxact",
            "--bus",
            "apb",
            "--ipxact-version",
            version,
        ]
    )
    expected = {
        "sys_cfg": (3, "0x40050000"),
        "sys_status": (2, "0x40050400"),
        "sys_irq": (1, "0x40050500"),
    }
    ns = IPXACT_NAMESPACES[version]
    for block, (nregs, base) in expected.items():
        folder = out / "soc_multiblock" / block
        xml_path = folder / f"{block}.xml"
        rtl_path = folder / f"{block}_apb_rf.v"
        assert xml_path.is_file()
        assert rtl_path.is_file()
        text = xml_path.read_text(encoding="utf-8")
        assert f'xmlns:ipxact="{ns}"' in text
        root = ET.fromstring(text)
        assert root.tag == f"{{{ns}}}component"
        assert _child_tags_ns(root, ns) == [
            "vendor",
            "library",
            "name",
            "version",
            "memoryMaps",
            "model",
            "fileSets",
            "parameters",
        ]
        assert _text_ns(root, "name", ns) == f"{block}_apb_rf"
        assert _xml_parameters(root, version) == {"DW": "31", "AW": "11"}
        assert _xml_filesets(root, version) == [
            (DEFAULT_FILESET_NAME, [(f"{block}_apb_rf.v", "verilogSource")])
        ]
        assert _xml_ports(root, version) == _rtl_ports(
            rtl_path.read_text(encoding="utf-8")
        )
        ab = root.find(
            f"{{{ns}}}memoryMaps/{{{ns}}}memoryMap/{{{ns}}}addressBlock"
        )
        assert ab is not None
        assert _text_ns(ab, "baseAddress", ns) == base
        assert len(ab.findall(f"{{{ns}}}register")) == nregs
