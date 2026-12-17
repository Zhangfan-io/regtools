"""Every generated artifact must carry author + repository attribution."""

from __future__ import annotations

from pathlib import Path

from docx import Document

from regtools.backends.c_header import generate_c_header
from regtools.backends.docx import build_document
from regtools.backends.rtl import generate_verilog, generate_verilog_header
from regtools.branding import AUTHOR, REPO_URL
from regtools.models import (
    AccessType,
    BusType,
    Field,
    HwAccess,
    Module,
    Register,
    SwAccess,
    access_type_to_pair,
)


def _module() -> Module:
    sw, hw = access_type_to_pair(AccessType.RF_RW)
    return Module(
        name="brand_demo",
        bus=BusType.APB,
        data_width=32,
        addr_width=12,
        registers=[
            Register(
                name="CTRL",
                base_addr=0x40000000,
                offset=0,
                fields=[
                    Field(
                        name="EN",
                        msb=0,
                        lsb=0,
                        width=1,
                        sw_access=sw,
                        hw_access=hw,
                        reset="0",
                    )
                ],
            )
        ],
    )


def test_rtl_and_headers_mention_author_and_repo() -> None:
    mod = _module()
    rtl = generate_verilog(mod)
    cheader = generate_c_header(mod)
    vheader = generate_verilog_header(mod)

    assert AUTHOR in rtl and REPO_URL in rtl
    assert AUTHOR in cheader and REPO_URL in cheader
    assert AUTHOR in vheader and REPO_URL in vheader
    assert rtl.splitlines()[2].startswith("//  Project:")
    assert REPO_URL in rtl.splitlines()[2]
    assert AUTHOR in rtl.splitlines()[2]


def test_docx_core_properties_and_body_mention_author_and_repo() -> None:
    doc = build_document(_module())
    props = doc.core_properties
    assert props.author == AUTHOR
    assert props.last_modified_by == AUTHOR
    assert REPO_URL in (props.comments or "")
    body = "\n".join(p.text for p in doc.paragraphs)
    assert AUTHOR in body and REPO_URL in body
