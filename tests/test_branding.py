"""Every generated artifact must carry standard project + copyright attribution."""

from __future__ import annotations

from regtools.backends.c_header import generate_c_header
from regtools.backends.docx import build_document
from regtools.backends.rtl import generate_verilog, generate_verilog_header
from regtools.branding import AUTHOR, LEGAL_LINE, REPO_URL
from regtools.models import (
    AccessType,
    BusType,
    Field,
    Module,
    Register,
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


def test_rtl_and_headers_use_standard_banner_and_spdx() -> None:
    mod = _module()
    for text in (generate_verilog(mod), generate_c_header(mod), generate_verilog_header(mod)):
        assert REPO_URL in text
        assert AUTHOR in text
        assert "Copyright (c) 2026 zhangfan" in text
        assert "SPDX-License-Identifier: MIT" in text
        assert "regtools v1.2.0" in text
        assert "do not edit" in text.lower()

    rtl = generate_verilog(mod)
    assert rtl.splitlines()[1].startswith("//  regtools v1.2.0")
    assert rtl.splitlines()[2].startswith("//  Copyright (c) 2026 zhangfan")
    assert LEGAL_LINE in rtl


def test_docx_core_properties_and_body_mention_author_and_repo() -> None:
    doc = build_document(_module())
    props = doc.core_properties
    assert props.author == AUTHOR
    assert props.last_modified_by == AUTHOR
    assert REPO_URL in (props.comments or "")
    assert "SPDX-License-Identifier: MIT" in (props.comments or "")
    body = "\n".join(p.text for p in doc.paragraphs)
    assert AUTHOR in body and REPO_URL in body
    assert "Copyright (c) 2026 zhangfan" in body
