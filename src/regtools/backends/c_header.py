"""Generate C header files describing register offsets and bit fields."""

from __future__ import annotations

import re
from collections import Counter

from regtools.branding import BANNER_LINE, DO_NOT_EDIT, LEGAL_LINE
from regtools.models import AccessType, Field, Module


def c_ident(name: str) -> str:
    """Normalize a name to an uppercase C identifier."""
    s = re.sub(r"[^A-Za-z0-9_]", "_", name.strip())
    if not s:
        s = "X"
    if s[0].isdigit():
        s = "_" + s
    return s.upper()


def _module_prefix(module: Module) -> str:
    return c_ident(module.name)


def _infer_block_base(module: Module) -> int:
    """Most common register BaseAddr; fallback to minimum abs address."""
    if not module.registers:
        return 0
    bases = [r.base_addr for r in module.registers]
    common, _ = Counter(bases).most_common(1)[0]
    return common


def _bit_mask(width: int) -> int:
    if width >= 32:
        return 0xFFFFFFFF
    return (1 << width) - 1


_CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")


def _sw_access_comment(field: Field) -> str:
    """AccessType label in field comments (RF_RW / EXT_WT / …)."""
    return field.access_type.value


def _header_comment_text(text: str | None) -> str:
    """Title/function for C comments; omit the snippet if it contains CJK."""
    if not text:
        return ""
    s = text.replace("\n", " ").strip()
    if not s or _CJK_RE.search(s):
        return ""
    return s


def _ordered_bases(module: Module) -> list[int]:
    """Unique BaseAddr values in first-seen order."""
    seen: set[int] = set()
    out: list[int] = []
    for reg in module.registers:
        if reg.base_addr not in seen:
            seen.add(reg.base_addr)
            out.append(reg.base_addr)
    return out


def generate_c_header(module: Module) -> str:
    """Emit a CMSIS-style C header with offsets, Pos/Msk, and Get/Set helpers.

    Requires a validated Module (calls ``ensure_valid``).

    - Single BaseAddr: ``BASE_ADDR`` + per-register ``OFFSET`` / ``ADDR``
    - Multiple BaseAddr: absolute ``ADDR``; section comments + ``BASE_N_ADDR``
    """
    from regtools.validate import ensure_valid

    module = ensure_valid(module)
    prefix = _module_prefix(module)
    guard = f"{prefix}_REGS_H"
    bases = _ordered_bases(module)
    single_base = len(bases) <= 1
    block_base = _infer_block_base(module) if single_base else 0

    lines: list[str] = [
        f"/* {BANNER_LINE} */",
        f"/* {LEGAL_LINE} */",
        f"/* {DO_NOT_EDIT} */",
        f"/* Module: {module.name}  bus: {module.bus.value} */",
    ]
    if module.bus.value == "ahb":
        lines.append(
            "/* AHB-Lite: HTRANS[1] required; byte enables from HSIZE/HADDR; "
            "HBURST ignored; HRESP always OKAY. */"
        )
    elif module.bus.value == "axi4lite":
        lines.append(
            "/* AXI4-Lite: 32-bit word-aligned decode; AW/W independent order; "
            "WSTRB byte lanes; BRESP/RRESP always OKAY. */"
        )
    if any(r.has_ext_wt for r in module.registers):
        lines.append(
            "/* HW integration: EXT_WT fields use *_wen for write strobe "
            "(do not rely on *_sel alone). */"
        )
    lines.extend(
        [
            f"#ifndef {guard}",
            f"#define {guard}",
            "",
            "#ifdef __cplusplus",
            'extern "C" {',
            "#endif",
            "",
            "#include <stdint.h>",
            "",
        ]
    )

    if single_base:
        lines.append(f"#define {prefix}_BASE_ADDR  0x{block_base:08X}u")
        lines.append("")
        lines.append("/* -------------------------------------------------------------------------- */")
        lines.append("/* Register offsets (relative to BASE_ADDR) and absolute addresses        */")
        lines.append("/* -------------------------------------------------------------------------- */")
        for reg in module.registers:
            rname = c_ident(reg.name)
            off = reg.abs_addr - block_base
            lines.append(f"#define {prefix}_{rname}_OFFSET  0x{off:X}u")
            lines.append(
                f"#define {prefix}_{rname}_ADDR    "
                f"({prefix}_BASE_ADDR + {prefix}_{rname}_OFFSET)"
            )
            title = _header_comment_text(reg.title)
            if title:
                lines.append(f"/* {reg.name}: {title} */")
            lines.append(
                f"#define {prefix}_{rname}  (*(volatile uint32_t *)({prefix}_{rname}_ADDR))"
            )
            lines.append("")
    else:
        lines.append("/* Multi-base module: addresses are absolute; BASE_N_ADDR names each block. */")
        lines.append("/* -------------------------------------------------------------------------- */")
        lines.append("/* BaseAddr blocks                                                            */")
        lines.append("/* -------------------------------------------------------------------------- */")
        for i, base in enumerate(bases):
            lines.append(f"#define {prefix}_BASE_{i}_ADDR  0x{base:08X}u")
        lines.append("")
        lines.append("/* -------------------------------------------------------------------------- */")
        lines.append("/* Register absolute addresses (grouped by BaseAddr)                          */")
        lines.append("/* -------------------------------------------------------------------------- */")
        for i, base in enumerate(bases):
            lines.append(f"/* ---- BaseAddr 0x{base:08X} ({prefix}_BASE_{i}_ADDR) ---- */")
            for reg in module.registers:
                if reg.base_addr != base:
                    continue
                rname = c_ident(reg.name)
                off = reg.abs_addr - base
                lines.append(f"#define {prefix}_{rname}_OFFSET  0x{off:X}u")
                lines.append(
                    f"#define {prefix}_{rname}_ADDR    0x{reg.abs_addr:08X}u"
                )
                title = _header_comment_text(reg.title)
                if title:
                    lines.append(f"/* {reg.name}: {title} */")
                lines.append(
                    f"#define {prefix}_{rname}  "
                    f"(*(volatile uint32_t *)({prefix}_{rname}_ADDR))"
                )
                lines.append("")

    lines.append("/* -------------------------------------------------------------------------- */")
    lines.append("/* Bit-field Pos / Msk / Get / Set                                              */")
    lines.append("/* -------------------------------------------------------------------------- */")

    for reg in module.registers:
        rname = c_ident(reg.name)
        for field in reg.fields:
            fname = c_ident(field.name)
            tag = f"{prefix}_{rname}_{fname}"
            access = _sw_access_comment(field)
            desc = _header_comment_text(field.function or field.description)
            comment_bits = f"[{field.msb}:{field.lsb}] {access} reset=0x{field.reset}"
            if desc:
                comment_bits += f" - {desc}"
            lines.append(f"/* {reg.name}.{field.name} {comment_bits} */")
            lines.append(f"#define {tag}_Pos  {field.lsb}u")
            mask = _bit_mask(field.width)
            if field.width == 1:
                lines.append(f"#define {tag}_Msk  (0x1u << {tag}_Pos)")
            else:
                lines.append(
                    f"#define {tag}_Msk  (0x{mask:X}u << {tag}_Pos)"
                )
            lines.append(
                f"#define {tag}_Get(reg)  "
                f"(((uint32_t)(reg) & {tag}_Msk) >> {tag}_Pos)"
            )
            if field.access_type is AccessType.EXT_STATUS:
                pass
            elif field.access_type in (AccessType.RF_W1C, AccessType.RF_STICKY):
                # Write-1-to-clear: build a bus write value; e.g. REG = TAG_Clr(1)
                label = field.access_type.value
                lines.append(
                    f"/* {label}: write 1s in val to clear; e.g. {prefix}_{rname} = "
                    f"{tag}_Clr(1) */"
                )
                lines.append(
                    f"#define {tag}_Clr(val)  "
                    f"((((uint32_t)(val) << {tag}_Pos) & {tag}_Msk))"
                )
            else:
                lines.append(
                    f"#define {tag}_Set(reg, val)  "
                    f"(((reg) & ~{tag}_Msk) | "
                    f"((((uint32_t)(val) << {tag}_Pos) & {tag}_Msk)))"
                )
            lines.append("")

    lines.extend(
        [
            "#ifdef __cplusplus",
            "}",
            "#endif",
            "",
            f"#endif /* {guard} */",
            "",
        ]
    )
    return "\n".join(lines)


def header_filename(module: Module) -> str:
    return f"{module.name.lower()}_regs.h"
