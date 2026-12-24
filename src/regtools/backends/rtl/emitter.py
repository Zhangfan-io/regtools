"""Emit APB/AHB-Lite/AXI4-Lite register-file Verilog from Module IR."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from regtools.bits import reserved_ranges
from regtools.branding import BANNER_LINE, DO_NOT_EDIT, LEGAL_LINE
from regtools.models import BusType, Field, Module, Register

_TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"

# OR-mux terms per intermediate group (keeps large RF timing manageable).
_READ_MUX_GROUP = 8
_INDENT = "    "


@dataclass(frozen=True)
class LogicPort:
    direction: str  # "input" | "output"
    kind: str  # "wire" | "reg"
    width: str  # "" or "[N:0]"
    name: str
    comment: str = ""


@dataclass(frozen=True)
class ByteLaneWrite:
    wr_idx: int
    lhs: str
    rhs: str
    # For W1C: lhs <= lhs & ~rhs; for store/pulse: lhs <= rhs
    mode: str = "store"  # "store" | "w1c"


@dataclass(frozen=True)
class StorageFieldWrite:
    signal: str
    width: int
    reset: str
    mode: str  # "store" | "w1c" | "pulse"
    lanes: list[ByteLaneWrite]


@dataclass(frozen=True)
class StorageBlock:
    """One always-block worth of SW-writable fields sharing a register select."""

    sel: str
    fields: list[StorageFieldWrite]


@dataclass(frozen=True)
class StickyField:
    signal: str
    width: int
    reset: str
    sel: str
    clear_expr: str  # width-bit mask: 1 = clear that bit on this cycle


@dataclass(frozen=True)
class WriteThrough:
    signal: str
    width: int
    msb: int
    lsb: int
    wen: str


@dataclass(frozen=True)
class RegSelect:
    name: str
    wen_name: str
    addr_lit: str
    as_port: bool
    wen_port: bool = False
    # AXI4-Lite has independent read/write channels: keep separate hit wires
    # so a simultaneous read and write to different registers cannot alias.
    wr_hit: str = ""
    rd_hit: str = ""


def _width_decl(width: int) -> str:
    if width == 1:
        return ""
    return f"[{width - 1}:0]"


def verilog_module_name(module: Module) -> str:
    bus = module.bus.value if isinstance(module.bus, BusType) else str(module.bus)
    return f"{module.name.lower()}_{bus}_rf"


def verilog_filename(module: Module) -> str:
    return f"{verilog_module_name(module)}.v"


def rtl_modules_for_emit(
    module: Module, bus: str | BusType | None = None
) -> list[Module]:
    """Module copies to write as ``.v`` files.

    Default (``bus is None``): both APB and AHB-Lite (unchanged default output).
    If ``bus`` is set (including ``axi4-lite`` / ``axi4lite`` / ``axil``),
    only that variant.
    """
    if bus is None:
        buses: tuple[BusType, ...] = (BusType.APB, BusType.AHB)
    else:
        buses = (BusType.parse(bus),)
    return [replace(module, bus=b) for b in buses]


def build_bus_ports(bus: str | BusType) -> list[LogicPort]:
    """Bus-side RTL ports for APB / AHB-Lite / AXI4-Lite.

    Shared by the RTL template, the Verilog `.vh` header and the IP-XACT
    component emitter so all generated artifacts expose identical ports.
    """
    bus = BusType.parse(bus)
    if bus is BusType.APB:
        return [
            LogicPort("input", "wire", "", "pclk"),
            LogicPort("input", "wire", "", "prstn"),
            LogicPort("input", "wire", "[AW:0]", "paddr"),
            LogicPort("input", "wire", "", "psel"),
            LogicPort("input", "wire", "", "penable"),
            LogicPort("input", "wire", "", "pwrite"),
            LogicPort("input", "wire", "[DW:0]", "pwdata"),
            LogicPort("input", "wire", "[3:0]", "pstrb"),
            LogicPort("output", "wire", "", "pready"),
            LogicPort("output", "wire", "", "pslverr"),
            LogicPort("output", "wire", "[31:0]", "prdata"),
        ]
    if bus is BusType.AXI4LITE:
        return [
            LogicPort("input", "wire", "", "aclk"),
            LogicPort("input", "wire", "", "aresetn"),
            # Write address channel
            LogicPort("input", "wire", "[AW:0]", "awaddr"),
            LogicPort("input", "wire", "", "awvalid"),
            LogicPort("output", "wire", "", "awready"),
            # Write data channel
            LogicPort("input", "wire", "[DW:0]", "wdata"),
            LogicPort("input", "wire", "[3:0]", "wstrb"),
            LogicPort("input", "wire", "", "wvalid"),
            LogicPort("output", "wire", "", "wready"),
            # Write response channel
            LogicPort("output", "wire", "[1:0]", "bresp"),
            LogicPort("output", "wire", "", "bvalid"),
            LogicPort("input", "wire", "", "bready"),
            # Read address channel
            LogicPort("input", "wire", "[AW:0]", "araddr"),
            LogicPort("input", "wire", "", "arvalid"),
            LogicPort("output", "wire", "", "arready"),
            # Read data channel
            LogicPort("output", "wire", "[31:0]", "rdata"),
            LogicPort("output", "wire", "[1:0]", "rresp"),
            LogicPort("output", "wire", "", "rvalid"),
            LogicPort("input", "wire", "", "rready"),
        ]
    return [
        LogicPort("input", "wire", "", "hclk"),
        LogicPort("input", "wire", "", "hrstn"),
        LogicPort("input", "wire", "", "hsel"),
        LogicPort("input", "wire", "[AW:0]", "haddr"),
        LogicPort("input", "wire", "[DW:0]", "hwdata"),
        LogicPort(
            "input",
            "wire",
            "[2:0]",
            "hburst",
            comment="unused (AHB-Lite regfile; ignore burst type)",
        ),
        LogicPort("input", "wire", "[2:0]", "hsize"),
        LogicPort("input", "wire", "[1:0]", "htrans"),
        LogicPort("input", "wire", "", "hwrite"),
        LogicPort("input", "wire", "", "hreadyin"),
        LogicPort("output", "wire", "", "hreadyout"),
        LogicPort("output", "wire", "[1:0]", "hresp"),
        LogicPort("output", "wire", "[31:0]", "hrdata"),
    ]


def _bus_ports(bus: BusType) -> list[LogicPort]:
    """Backward-compatible private alias for :func:`build_bus_ports`."""
    return build_bus_ports(bus)


def build_module_parameters(module: Module) -> list[tuple[str, int]]:
    """RTL module ``#(...)`` parameters and their default integer values.

    Ordered as in the generated Verilog header (``DW`` then ``AW``); shared
    with the IP-XACT component emitter.
    """
    return [
        ("DW", module.data_width - 1),
        ("AW", module.addr_width - 1),
    ]


def build_module_ports(module: Module) -> list[LogicPort]:
    """All RTL module ports in declaration order: bus ports then logic ports."""
    bus = BusType.parse(module.bus)
    return build_bus_ports(bus) + build_logic_ports(module)


def _format_port_line(
    port: LogicPort,
    *,
    width_col: int,
    name_col: int,
    comma: bool,
) -> str:
    width = (port.width or "").rjust(width_col)
    suffix = "," if comma else ""
    name_out = f"{port.name}{suffix}"
    comment = ""
    if port.comment:
        name_out = name_out.ljust(name_col + 1)
        comment = f" // {port.comment}"
    return (
        f"{_INDENT}{port.direction:<6} {port.kind:<4} {width} {name_out}{comment}"
    ).rstrip()


def render_port_list(
    bus_ports: list[LogicPort],
    logic_ports: list[LogicPort],
    *,
    is_apb: bool,
    is_axi4lite: bool = False,
) -> str:
    """ANSI port list: 4-space indent, aligned dir/kind/width/name columns."""
    all_ports = bus_ports + logic_ports
    width_col = max((len(p.width) for p in all_ports), default=0)
    name_col = max((len(p.name) for p in all_ports), default=0)

    def fmt(port: LogicPort, comma: bool) -> str:
        return _format_port_line(
            port, width_col=width_col, name_col=name_col, comma=comma
        )

    lines = [f"{_INDENT}// cfg bus connection"]
    n_bus = len(bus_ports)
    for i, port in enumerate(bus_ports):
        more = i < n_bus - 1 or bool(logic_ports)
        lines.append(fmt(port, comma=more))
        if i == 1:
            lines.append("")

    if logic_ports:
        lines.append(f"{_INDENT}// logic connection")
        lines.append(
            f"{_INDENT}// EXT_WT: use *_wen (not *_sel alone) as the SW write strobe."
        )
        if is_apb:
            lines.append(
                f"{_INDENT}// On APB, SETUP may assert *_sel before ENABLE write."
            )
        elif is_axi4lite:
            lines.append(
                f"{_INDENT}// On AXI4-Lite, *_sel pulses on the AW/W write commit "
                "cycle and on read address hits."
            )
        else:
            lines.append(
                f"{_INDENT}// On AHB-Lite, *_sel is data-phase registered; "
                "still use *_wen for writes (sel also on reads)."
            )
        n_logic = len(logic_ports)
        for i, port in enumerate(logic_ports):
            lines.append(fmt(port, comma=i < n_logic - 1))
    return "\n".join(lines)


def _signal(reg: Register, field: Field) -> str:
    return field.signal_name(reg.name)


def _sel_name(reg: Register) -> str:
    return f"{reg.signal_prefix}_sel"


def _wen_name(reg: Register) -> str:
    return f"{reg.signal_prefix}_wen"


def _decode_addr_lit(reg: Register, addr_width: int) -> str:
    low = reg.decode_addr(addr_width)
    hex_digits = (addr_width + 3) // 4
    return f"{addr_width}'h{low:0{hex_digits}X}"


def bit8_align_lanes(
    msb: int,
    lsb: int,
    width: int,
    signal: str,
    wdata: str,
    *,
    mode: str = "store",
) -> list[ByteLaneWrite]:
    """Split a field write across byte-enable lanes (``reg_wr[3:0]``).

    For each byte lane ``i`` covering bus bits ``[8*i+7 : 8*i]``, take the
    intersection with the field ``[msb:lsb]`` and emit a lane write of the
    corresponding slice of ``signal`` from ``wdata``.
    """
    lanes: list[ByteLaneWrite] = []

    for wr_idx in range(4):
        lane_lo = wr_idx * 8
        lane_hi = lane_lo + 7
        if msb < lane_lo or lsb > lane_hi:
            continue

        bus_lo = max(lsb, lane_lo)
        bus_hi = min(msb, lane_hi)
        field_lo = bus_lo - lsb
        field_hi = bus_hi - lsb

        if width == 1:
            index_str = ""
        elif field_hi == field_lo:
            index_str = f"[{field_hi}]"
        else:
            index_str = f"[{field_hi}:{field_lo}]"

        lhs = f"{signal}{index_str}"
        if bus_lo == bus_hi:
            rhs = f"{wdata}[{bus_hi}]"
        else:
            rhs = f"{wdata}[{bus_hi}:{bus_lo}]"
        lanes.append(ByteLaneWrite(wr_idx=wr_idx, lhs=lhs, rhs=rhs, mode=mode))

    return lanes


def build_logic_ports(module: Module) -> list[LogicPort]:
    """Logic-side ports; emit *_sel / *_wen at most once per EXT_WT reg."""
    ports: list[LogicPort] = []
    sel_emitted: set[str] = set()
    wen_emitted: set[str] = set()

    for reg in module.registers:
        for field in reg.fields:
            sig = _signal(reg, field)
            wdecl = _width_decl(field.width)

            if field.is_rf_storage_write:
                ports.append(LogicPort("output", "reg", wdecl, sig))
            elif field.is_rf_sticky:
                ports.append(
                    LogicPort(
                        "input",
                        "wire",
                        wdecl,
                        f"{sig}_set",
                        comment="HW set (sticky); sync if async",
                    )
                )
                ports.append(
                    LogicPort(
                        "output",
                        "reg",
                        wdecl,
                        sig,
                        comment="sticky status (SW W1C clears)",
                    )
                )
            elif field.is_ext_status:
                ports.append(
                    LogicPort(
                        "input",
                        "wire",
                        wdecl,
                        sig,
                        comment="async from HW - synchronize before use if needed",
                    )
                )
            elif field.is_ext_wt:
                sel = _sel_name(reg)
                wen = _wen_name(reg)
                if sel not in sel_emitted:
                    bus_val = module.bus.value
                    if bus_val == "apb":
                        sel_comment = "address hit (APB SETUP may assert early)"
                    elif bus_val == "axi4lite":
                        sel_comment = (
                            "address hit (write commit or read response decode)"
                        )
                    else:
                        sel_comment = (
                            "address hit (data-phase registered on AHB-Lite)"
                        )
                    ports.append(
                        LogicPort(
                            "output",
                            "wire",
                            "",
                            sel,
                            comment=sel_comment,
                        )
                    )
                    sel_emitted.add(sel)
                if wen not in wen_emitted:
                    ports.append(
                        LogicPort(
                            "output",
                            "wire",
                            "",
                            wen,
                            comment="write strobe: sel && |reg_wr (use this, not sel alone)",
                        )
                    )
                    wen_emitted.add(wen)
                ports.append(
                    LogicPort(
                        "output",
                        "wire",
                        wdecl,
                        f"{sig}_wrdata",
                        comment="valid only while wen; else 0",
                    )
                )
                ports.append(LogicPort("input", "wire", wdecl, sig))

    return ports


def build_selects(module: Module, *, is_axi4lite: bool = False) -> list[RegSelect]:
    out: list[RegSelect] = []
    for reg in module.registers:
        sel = _sel_name(reg)
        out.append(
            RegSelect(
                name=sel,
                wen_name=_wen_name(reg),
                addr_lit=_decode_addr_lit(reg, module.addr_width),
                as_port=reg.has_ext_wt,
                wen_port=reg.has_ext_wt,
                wr_hit=f"{sel}_wr" if is_axi4lite else "",
                rd_hit=f"{sel}_rd" if is_axi4lite else "",
            )
        )
    return out


def _sticky_clear_expr(
    msb: int,
    lsb: int,
    width: int,
    sel: str,
    wdata: str,
) -> str:
    """Combinational clear mask for sticky W1C (field-relative, width bits)."""
    terms: list[str] = []
    for wr_idx in range(4):
        lane_lo = wr_idx * 8
        lane_hi = lane_lo + 7
        if msb < lane_lo or lsb > lane_hi:
            continue
        bus_lo = max(lsb, lane_lo)
        bus_hi = min(msb, lane_hi)
        field_lo = bus_lo - lsb
        field_hi = bus_hi - lsb
        pad_hi = width - 1 - field_hi
        pad_lo = field_lo
        if bus_lo == bus_hi:
            mid = f"{wdata}[{bus_hi}]"
        else:
            mid = f"{wdata}[{bus_hi}:{bus_lo}]"
        pieces: list[str] = []
        if pad_hi:
            pieces.append(f"{pad_hi}'b0")
        pieces.append(mid)
        if pad_lo:
            pieces.append(f"{pad_lo}'b0")
        vec = pieces[0] if len(pieces) == 1 else "{" + ", ".join(pieces) + "}"
        terms.append(f"(({sel} && reg_wr[{wr_idx}]) ? ({vec}) : {width}'b0)")
    if not terms:
        return f"{width}'b0"
    if len(terms) == 1:
        return terms[0]
    return " | ".join(terms)


def build_storage_blocks(
    module: Module,
    wdata: str,
    *,
    sel_names: dict[str, str] | None = None,
) -> list[StorageBlock]:
    """Group SW-writable fields by register into one always-block each."""
    blocks: list[StorageBlock] = []
    for reg in module.registers:
        fields: list[StorageFieldWrite] = []
        for field in reg.fields:
            if not field.is_rf_storage_write:
                continue
            if field.is_rf_w1c:
                mode = "w1c"
            elif field.is_rf_pulse:
                mode = "pulse"
            else:
                mode = "store"
            sig = _signal(reg, field)
            fields.append(
                StorageFieldWrite(
                    signal=sig,
                    width=field.width,
                    reset=field.reset,
                    mode=mode,
                    lanes=bit8_align_lanes(
                        field.msb,
                        field.lsb,
                        field.width,
                        sig,
                        wdata,
                        mode="w1c" if mode == "w1c" else "store",
                    ),
                )
            )
        if fields:
            block_sel = sel_names.get(reg.name) if sel_names else None
            blocks.append(
                StorageBlock(sel=block_sel or _sel_name(reg), fields=fields)
            )
    return blocks


def build_sticky_fields(
    module: Module,
    wdata: str,
    *,
    sel_names: dict[str, str] | None = None,
) -> list[StickyField]:
    out: list[StickyField] = []
    for reg in module.registers:
        sel = (
            sel_names.get(reg.name, _sel_name(reg))
            if sel_names
            else _sel_name(reg)
        )
        for field in reg.fields:
            if not field.is_rf_sticky:
                continue
            sig = _signal(reg, field)
            out.append(
                StickyField(
                    signal=sig,
                    width=field.width,
                    reset=field.reset,
                    sel=sel,
                    clear_expr=_sticky_clear_expr(
                        field.msb, field.lsb, field.width, sel, wdata
                    ),
                )
            )
    return out


def build_write_throughs(module: Module) -> list[WriteThrough]:
    out: list[WriteThrough] = []
    for reg in module.registers:
        wen = _wen_name(reg)
        for field in reg.fields:
            if not field.is_ext_wt:
                continue
            out.append(
                WriteThrough(
                    signal=_signal(reg, field),
                    width=field.width,
                    msb=field.msb,
                    lsb=field.lsb,
                    wen=wen,
                )
            )
    return out


def build_read_concat(reg: Register) -> str:
    """MSB-first concat for one register word; WO/pulse → zeros; gaps → 0.

    Includes every field (fixes legacy AHB skip of the last field).
    """
    if not reg.fields:
        return "32'b0"

    parts: list[str] = []
    first = reg.fields[0]
    if first.msb < 31:
        parts.append(f"{31 - first.msb}'b0")

    for i, field in enumerate(reg.fields):
        if i > 0:
            prev = reg.fields[i - 1]
            if prev.lsb > field.msb + 1:
                gap = prev.lsb - (field.msb + 1)
                parts.append(f"{gap}'b0")

        if field.reads_as_zero:
            parts.append(f"{field.width}'b0")
        else:
            parts.append(_signal(reg, field))

    last = reg.fields[-1]
    if last.lsb != 0:
        parts.append(f"{last.lsb}'b0")

    return ",".join(parts)


def build_read_terms(
    module: Module, *, sel_names: dict[str, str] | None = None
) -> list[dict[str, str]]:
    return [
        {
            "sel": (
                sel_names.get(reg.name, _sel_name(reg))
                if sel_names
                else _sel_name(reg)
            ),
            "concat": build_read_concat(reg),
        }
        for reg in module.registers
        if reg.fields
    ]


def _format_or_assign(
    lhs: str,
    terms: list[dict[str, str]],
    *,
    decl: str = "assign",
) -> str:
    """``decl lhs = t0 | t1 | ...;`` with 4-space indent and aligned ``|``."""

    def _term_expr(t: dict[str, str]) -> str:
        return f"({{32{{{t['sel']}&&reg_rd}}}}&{{{t['concat']}}})"

    prefix = f"{_INDENT}{decl} {lhs} = "
    pad = " " * (len(prefix) - 2)
    lines = [f"{prefix}{_term_expr(terms[0])}"]
    for t in terms[1:]:
        lines.append(f"{pad}| {_term_expr(t)}")
    lines[-1] += ";"
    return "\n".join(lines)


def build_read_mux(
    module: Module, rdata: str, *, sel_names: dict[str, str] | None = None
) -> str:
    """Bus read data mux: flat OR for small RF, grouped OR for large."""
    terms = build_read_terms(module, sel_names=sel_names)
    if not terms:
        return f"{_INDENT}assign {rdata} = 32'b0;"

    if len(terms) <= _READ_MUX_GROUP:
        return _format_or_assign(rdata, terms)

    lines: list[str] = [
        f"{_INDENT}// Grouped OR-mux ({_READ_MUX_GROUP} terms/group) for timing",
    ]
    group_names: list[str] = []
    for g, start in enumerate(range(0, len(terms), _READ_MUX_GROUP)):
        chunk = terms[start : start + _READ_MUX_GROUP]
        gname = f"{rdata}_g{g}"
        group_names.append(gname)
        lines.append(_format_or_assign(gname, chunk, decl="wire [31:0]"))
    lines.append(f"{_INDENT}assign {rdata} = {' | '.join(group_names)};")
    return "\n".join(lines)


def build_reserved_comments(module: Module) -> list[str]:
    comments: list[str] = []
    for reg in module.registers:
        gaps = reserved_ranges(reg, module.data_width)
        if not gaps:
            continue
        gap_s = ", ".join(f"[{hi}:{lo}]" for hi, lo in gaps)
        comments.append(
            f"{reg.name}: reserved/padding bits read as 0, writes ignored: {gap_s}"
        )
    return comments


def _jinja_env() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(_TEMPLATE_DIR)),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )


def generate_verilog(module: Module) -> str:
    """Generate a complete ``{name}_{bus}_rf`` Verilog module.

    Requires a validated Module (calls ``ensure_valid``).
    """
    from regtools.validate import ensure_valid

    module = ensure_valid(module)
    bus = module.bus
    if isinstance(bus, str):
        bus = BusType.parse(bus)

    is_apb = bus is BusType.APB
    is_ahb = bus is BusType.AHB
    is_axi4lite = bus is BusType.AXI4LITE
    if is_apb:
        wdata = "pwdata"
        rdata = "prdata"
        clk = "pclk"
        rstn = "prstn"
    elif is_ahb:
        wdata = "hwdata"
        rdata = "hrdata"
        clk = "hclk"
        rstn = "hrstn"
    else:  # AXI4-Lite
        # Bus wrapper latches AW/W independently and exposes a single write
        # commit cycle; reg_core uses that muxed/latched write data signal.
        wdata = "reg_wdata"
        rdata = "rdata"
        clk = "aclk"
        rstn = "aresetn"

    selects = build_selects(module, is_axi4lite=is_axi4lite)
    wr_sel_names = (
        {reg.name: f"{_sel_name(reg)}_wr" for reg in module.registers}
        if is_axi4lite
        else None
    )
    rd_sel_names = (
        {reg.name: f"{_sel_name(reg)}_rd" for reg in module.registers}
        if is_axi4lite
        else None
    )
    sel_widths = [len(s.name) for s in selects]
    sel_widths.extend(len(s.wen_name) for s in selects if s.wen_port)
    if is_axi4lite:
        sel_widths.extend(len(s.wr_hit) for s in selects)
        sel_widths.extend(len(s.rd_hit) for s in selects)
    logic_ports = build_logic_ports(module)
    bus_ports = build_bus_ports(bus)
    parameters = dict(build_module_parameters(module))
    addr_word_mask = ((1 << module.addr_width) - 1) & ~0x3
    addr_hex_digits = (module.addr_width + 3) // 4
    ctx = {
        "description": module.name,
        "banner_line": BANNER_LINE,
        "legal_line": LEGAL_LINE,
        "do_not_edit": DO_NOT_EDIT,
        "module_name": verilog_module_name(module),
        "bus": bus.value,
        "is_apb": is_apb,
        "is_ahb": is_ahb,
        "is_axi4lite": is_axi4lite,
        "dw": parameters["DW"],
        "aw": parameters["AW"],
        # Register addresses are word-aligned; AHB byte/halfword HADDR carries
        # byte-lane offset in [1:0], and AXI4-Lite byte addresses are masked to
        # the word boundary, so mask those bits when capturing reg_addr (and
        # AXI read addresses).
        "addr_word_mask_lit": (
            f"{module.addr_width}'h{addr_word_mask:0{addr_hex_digits}X}"
        ),
        "clk": clk,
        "rstn": rstn,
        "wdata": wdata,
        "rdata": rdata,
        "has_ext_wt": any(r.has_ext_wt for r in module.registers),
        "port_list": render_port_list(
            bus_ports, logic_ports, is_apb=is_apb, is_axi4lite=is_axi4lite
        ),
        "selects": selects,
        "sel_name_width": max(sel_widths, default=0),
        "storage_blocks": build_storage_blocks(
            module, wdata, sel_names=wr_sel_names
        ),
        "sticky_fields": build_sticky_fields(
            module, wdata, sel_names=wr_sel_names
        ),
        "write_throughs": build_write_throughs(module),
        "read_mux": build_read_mux(module, rdata, sel_names=rd_sel_names),
        "reserved_comments": build_reserved_comments(module),
        "ro_comments": [
            f"{_signal(reg, f)} is EXT_STATUS (read-only from SW)"
            for reg in module.registers
            for f in reg.fields
            if f.is_ext_status
        ],
    }

    template = _jinja_env().get_template("rf.v.j2")
    return template.render(**ctx)
