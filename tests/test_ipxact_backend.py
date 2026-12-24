"""Tests for the IP-XACT 1685-2014 component (.xml) export backend."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from regtools.backends.ipxact import (
    DEFAULT_LIBRARY,
    DEFAULT_MEMORY_MAP_NAME,
    DEFAULT_VENDOR,
    DEFAULT_VERSION,
    IPXACT_FIELD_ACCESS,
    IPXACT_NS,
    IPXACT_VOLATILE,
    IPXACT_W1C,
    IpxactVlnv,
    generate_ipxact,
    ipxact_filename,
    register_access,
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
    ]
    assert _text(root, "vendor") == "zhangfan.io"
    assert _text(root, "library") == "autointeg"
    assert _text(root, "name") == "access_kinds"
    assert _text(root, "version") == "1.0"

    # Pure memoryMap component: no ports, bus interfaces, model or file sets.
    for absent in (
        "busInterfaces",
        "indirectInterfaces",
        "channels",
        "addressSpaces",
        "model",
        "fileSets",
        "ports",
    ):
        assert root.find(f".//ipxact:{absent}", NS) is None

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
            "--ipxact-version",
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
