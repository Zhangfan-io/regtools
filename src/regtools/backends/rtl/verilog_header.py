"""Generate ``{name}_rf.vh`` as classic Verilog multi-line `` `define `` macros.

Compile flow (portable)::

    // each .v that expands the macros — include once at file top
    `include "rcc_rf.vh"

    module top;
        `rcc_regfile_declare
        rcc_apb_rf u_rcc ( /* bus ports hand-written */
            `rcc_regfile_connect
        );
    endmodule

    module leaf (
        input clk
        `rcc_regfile_input
    );
    // instance of leaf: `rcc_regfile_connect_input

Design (full fanout)
--------------------
Every consumer takes the **complete** RF logic-side port set.  Unused leaf
inputs are left to synthesis.  Port lists come from the same
``build_logic_ports`` as ``*_rf.v``.

Macros (``{n}`` = module name lower):

- `` `{n}_regfile_declare ``         — all logic ``wire`` (top, once)
- `` `{n}_regfile_input ``           — RF→fabric as ``input`` (leading comma)
- `` `{n}_regfile_output ``          — fabric→RF as ``output`` (leading comma)
- `` `{n}_regfile_ports ``           — input + output (bidir leaf)
- `` `{n}_regfile_connect ``         — all ``.sig(sig)`` (RF / full leaf)
- `` `{n}_regfile_connect_input ``   — RF→fabric connects (match ``_input``)
- `` `{n}_regfile_connect_output ``  — fabric→RF connects (match ``_output``)
- `` `{n}_regfile_tieoff ``          — assign fabric→RF nets to 0
"""

from __future__ import annotations

from regtools.branding import BANNER_LINE, DO_NOT_EDIT, LEGAL_LINE
from regtools.backends.rtl.emitter import LogicPort, build_logic_ports
from regtools.models import Module


def vh_filename(module: Module) -> str:
    return f"{module.name.lower()}_rf.vh"


def _macro_prefix(module: Module) -> str:
    """User-facing macro stem: ``rcc_regfile_*``."""
    return f"{module.name.lower()}_regfile"


def _wire_width(port: LogicPort) -> str:
    if not port.width:
        return ""
    return f"{port.width} "


def _zero_lit(port: LogicPort) -> str:
    if not port.width:
        return "1'b0"
    inner = port.width.strip()[1:-1]
    msb_s, _, lsb_s = inner.partition(":")
    width = int(msb_s) - int(lsb_s) + 1
    return f"{width}'b0"


def _emit_macro(name: str, body_lines: list[str]) -> list[str]:
    """Emit a multi-line `` `define ``; no ``//`` inside body (tool-safe)."""
    if not body_lines:
        return [f"`define {name} /* empty */", ""]
    lines = [f"`define {name} \\"]
    for i, bl in enumerate(body_lines):
        cont = " \\" if i < len(body_lines) - 1 else ""
        lines.append(f"\t{bl}{cont}")
    lines.append("")
    return lines


def generate_verilog_header(module: Module) -> str:
    """Emit ``{name}_rf.vh`` — include once, expand `` `{name}_regfile_* `` macros.

    Requires a validated Module (calls ``ensure_valid``).
    """
    from regtools.validate import ensure_valid

    module = ensure_valid(module)
    ports = build_logic_ports(module)
    to_fabric = [p for p in ports if p.direction == "output"]
    to_rf = [p for p in ports if p.direction == "input"]

    n = _macro_prefix(module)
    fname = vh_filename(module)
    guard = f"{module.name.upper()}_RF_VH"

    n_out = len(to_fabric)
    n_in = len(to_rf)

    declare_body: list[str] = []
    for port in to_fabric:
        declare_body.append(f"wire {_wire_width(port)}{port.name};")
    for port in to_rf:
        declare_body.append(f"wire {_wire_width(port)}{port.name};")

    input_body = [
        f", input {_wire_width(port)}{port.name}" for port in to_fabric
    ]
    output_body = [
        f", output {_wire_width(port)}{port.name}" for port in to_rf
    ]
    ports_body = input_body + output_body
    connect_body = [f", .{p.name}({p.name})" for p in ports]
    connect_in_body = [f", .{p.name}({p.name})" for p in to_fabric]
    connect_out_body = [f", .{p.name}({p.name})" for p in to_rf]
    tieoff_body = [f"assign {p.name} = {_zero_lit(p)};" for p in to_rf]

    lines: list[str] = [
        f"// {BANNER_LINE}",
        f"// {LEGAL_LINE}",
        f"// {DO_NOT_EDIT}",
        f"// Module: {module.name}  bus: {module.bus.value}",
        f"// Logic ports: {n_out} RF->fabric (config), {n_in} fabric->RF (status/set).",
        "//",
        "// Strategy: FULL FANOUT — every consumer takes the complete port set.",
        "// Unused leaf inputs are expected to be optimized away by synthesis.",
        "// After Excel/IR changes: regenerate; keep `include + macro call sites.",
        "//",
        "// Compile: include this file ONCE at the top of each .v that expands",
        "// the macros (loads `define into the compilation).  Then call macros",
        "// at the use site — do NOT wrap each use in define/include/undef.",
        "//",
        f'//   `include "{fname}"',
        "//",
        "// Macros:",
        f"//   `{n}_declare          // wires (top, once)",
        f"//   `{n}_input            // , input ...  (leaf consumes config)",
        f"//   `{n}_output           // , output ... (leaf drives into RF)",
        f"//   `{n}_ports            // input + output (bidir leaf)",
        f"//   `{n}_connect          // , .sig(sig)  (RF instance / full leaf)",
        f"//   `{n}_connect_input    // match `{n}_input leaf instance",
        f"//   `{n}_connect_output   // match `{n}_output leaf instance",
        f"//   `{n}_tieoff           // assign RF inputs to 0 (bring-up)",
        "//",
        "// --- top ---",
        f'//   `include "{fname}"',
        f"//   `{n}_declare",
        "//   <mod>_apb_rf / <mod>_ahb_rf u_rf ( /* bus hand-written */",
        f"//       `{n}_connect",
        "//   );",
        f"//   `{n}_tieoff   // optional",
        "//",
        "// --- leaf (config consumer) ---",
        f'//   `include "{fname}"',
        "//   module leaf (",
        "//       input clk",
        f"//       `{n}_input",
        "//   );",
        "//   leaf u_leaf (",
        "//       .clk(clk)",
        f"//       `{n}_connect_input",
        "//   );",
        "",
        f"`ifndef {guard}",
        f"`define {guard}",
        "",
    ]

    lines.extend(_emit_macro(f"{n}_declare", declare_body))
    lines.extend(_emit_macro(f"{n}_input", input_body))
    lines.extend(_emit_macro(f"{n}_output", output_body))
    lines.extend(_emit_macro(f"{n}_ports", ports_body))
    lines.extend(_emit_macro(f"{n}_connect", connect_body))
    lines.extend(_emit_macro(f"{n}_connect_input", connect_in_body))
    lines.extend(_emit_macro(f"{n}_connect_output", connect_out_body))
    lines.extend(_emit_macro(f"{n}_tieoff", tieoff_body))

    lines += [f"`endif  // {guard}", ""]
    return "\n".join(lines)
