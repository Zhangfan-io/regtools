"""regtools CLI: validate / dump-ir / generate / check from Excel or IR JSON."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from regtools.backends.ipxact import (
    DEFAULT_LIBRARY as IPXACT_DEFAULT_LIBRARY,
    DEFAULT_VENDOR as IPXACT_DEFAULT_VENDOR,
    DEFAULT_VERSION as IPXACT_DEFAULT_VERSION,
    IpxactVlnv,
)
from regtools.load import expand_inputs, load_module
from regtools.models import BusType
from regtools.validate import validate_report


def _parse_bus(value: str) -> BusType:
    try:
        return BusType.parse(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _parse_emit(value: str) -> set[str]:
    emit = {x.strip().lower() for x in value.split(",") if x.strip()}
    allowed = {
        "rtl",
        "c-header",
        "v-header",
        "ral",
        "systemrdl",
        "ipxact",
        "docx",
    }
    if not emit:
        raise argparse.ArgumentTypeError(
            "--emit is empty (use rtl, c-header, v-header, ral, "
            "systemrdl, ipxact, and/or docx)"
        )
    unknown = emit - allowed
    if unknown:
        raise argparse.ArgumentTypeError(
            f"unknown emit targets {sorted(unknown)}; allowed: {sorted(allowed)}"
        )
    return emit


def _print_warnings(warnings: list[str]) -> None:
    if not warnings:
        return
    print(f"WARN: {len(warnings)} warning(s):", file=sys.stderr)
    for w in warnings:
        print(f"  - {w}", file=sys.stderr)


def _resolve_inputs(args: argparse.Namespace) -> list[Path]:
    try:
        return expand_inputs(list(args.inputs))
    except FileNotFoundError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def _load_one(args: argparse.Namespace, path: Path, *, multi: bool):
    name = None if multi else args.name
    try:
        module = load_module(
            path,
            bus=args.bus,
            module_name=name,
            addr_width=args.addr_width,
        )
    except (OSError, ValueError, json.JSONDecodeError, KeyError) as exc:
        print(f"FAIL: cannot load {path}: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    report = validate_report(module)
    return module, report


def _cmd_validate(args: argparse.Namespace) -> int:
    inputs = _resolve_inputs(args)
    multi = len(inputs) > 1
    if args.name is not None and multi:
        print("FAIL: --name requires a single input", file=sys.stderr)
        return 1

    overall_ok = True
    payloads: list[dict] = []

    for path in inputs:
        module, report = _load_one(args, path, multi=multi)
        if args.format == "text":
            _print_warnings(report.warnings)
            if report.errors:
                overall_ok = False
                print(
                    f"FAIL: {len(report.errors)} error(s) in {path}",
                    file=sys.stderr,
                )
                for err in report.errors:
                    print(f"  - {err}", file=sys.stderr)
            else:
                nregs = len(module.registers)
                nfields = sum(len(r.fields) for r in module.registers)
                print(
                    f"OK: {module.name} ({nregs} registers, {nfields} fields, "
                    f"bus={module.bus.value}, addr_width={module.addr_width}, "
                    f"warnings={len(report.warnings)}) [{path}]"
                )
        else:
            if report.errors:
                overall_ok = False
            payloads.append(
                {
                    "path": str(path),
                    "module": module.name,
                    "bus": module.bus.value,
                    "addr_width": module.addr_width,
                    "registers": len(module.registers),
                    "fields": sum(len(r.fields) for r in module.registers),
                    **report.to_dict(),
                }
            )

    if args.format == "json":
        doc = {
            "ok": overall_ok,
            "results": payloads,
        }
        json.dump(doc, sys.stdout, indent=2, ensure_ascii=False)
        sys.stdout.write("\n")

    return 0 if overall_ok else 1


def _cmd_dump_ir(args: argparse.Namespace) -> int:
    inputs = _resolve_inputs(args)
    if len(inputs) != 1:
        print("FAIL: dump-ir requires exactly one input", file=sys.stderr)
        return 1

    path = inputs[0]
    module, report = _load_one(args, path, multi=False)
    _print_warnings(report.warnings)
    if report.errors:
        print(f"FAIL: {len(report.errors)} error(s) in {path}", file=sys.stderr)
        for err in report.errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    out = Path(args.output) if args.output else Path(f"{module.name}.ir.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(module.to_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out}")
    return 0


def _ipxact_vlnv(args: argparse.Namespace) -> IpxactVlnv:
    return IpxactVlnv(
        vendor=args.ipxact_vendor,
        library=args.ipxact_library,
        name=args.ipxact_name,
        version=args.ipxact_version,
    )


def _add_ipxact_options(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--ipxact-vendor",
        default=IPXACT_DEFAULT_VENDOR,
        help=f"IP-XACT VLNV vendor (default: {IPXACT_DEFAULT_VENDOR})",
    )
    p.add_argument(
        "--ipxact-library",
        default=IPXACT_DEFAULT_LIBRARY,
        help=f"IP-XACT VLNV library (default: {IPXACT_DEFAULT_LIBRARY})",
    )
    p.add_argument(
        "--ipxact-name",
        default=None,
        help="IP-XACT VLNV name (default: module name)",
    )
    p.add_argument(
        "--ipxact-version",
        default=IPXACT_DEFAULT_VERSION,
        help=f"IP-XACT VLNV version (default: {IPXACT_DEFAULT_VERSION})",
    )


def _emit_files(
    module,
    out_dir: Path,
    emit: set[str],
    *,
    bus_override: BusType | None = None,
    ipxact_vlnv: IpxactVlnv | None = None,
) -> list[Path]:
    from regtools.backends.c_header import generate_c_header, header_filename
    from regtools.backends.rtl import (
        generate_verilog,
        generate_verilog_header,
        rtl_modules_for_emit,
        verilog_filename,
        vh_filename,
    )

    wrote: list[Path] = []
    if "rtl" in emit:
        for rtl_mod in rtl_modules_for_emit(module, bus_override):
            path = out_dir / verilog_filename(rtl_mod)
            path.write_text(generate_verilog(rtl_mod), encoding="utf-8")
            wrote.append(path)
    if "c-header" in emit:
        path = out_dir / header_filename(module)
        path.write_text(generate_c_header(module), encoding="utf-8")
        wrote.append(path)
    if "v-header" in emit:
        path = out_dir / vh_filename(module)
        path.write_text(generate_verilog_header(module), encoding="utf-8")
        wrote.append(path)
    if "ral" in emit:
        from regtools.backends.ral import generate_ral, ral_filename

        path = out_dir / ral_filename(module)
        path.write_text(generate_ral(module), encoding="utf-8")
        wrote.append(path)
    if "systemrdl" in emit:
        from regtools.backends.systemrdl import generate_systemrdl, rdl_filename

        path = out_dir / rdl_filename(module)
        path.write_text(generate_systemrdl(module), encoding="utf-8")
        wrote.append(path)
    if "ipxact" in emit:
        from regtools.backends.ipxact import generate_ipxact, ipxact_filename

        path = out_dir / ipxact_filename(module)
        path.write_text(generate_ipxact(module, vlnv=ipxact_vlnv), encoding="utf-8")
        wrote.append(path)
    if "docx" in emit:
        from regtools.backends.docx import docx_filename, generate_docx

        path = generate_docx(module, out_dir / docx_filename(module))
        wrote.append(path)
    return wrote


def _planned_basenames(
    module,
    emit: set[str],
    *,
    bus_override: BusType | None = None,
) -> list[str]:
    from regtools.backends.ipxact import ipxact_filename
    from regtools.backends.ral import ral_filename
    from regtools.backends.rtl import rtl_modules_for_emit, verilog_filename
    from regtools.backends.systemrdl import rdl_filename

    names: list[str] = []
    if "rtl" in emit:
        names.extend(
            verilog_filename(m) for m in rtl_modules_for_emit(module, bus_override)
        )
    if "c-header" in emit:
        names.append(f"{module.name.lower()}_regs.h")
    if "v-header" in emit:
        names.append(f"{module.name.lower()}_rf.vh")
    if "ral" in emit:
        names.append(ral_filename(module))
    if "systemrdl" in emit:
        names.append(rdl_filename(module))
    if "ipxact" in emit:
        names.append(ipxact_filename(module))
    if "docx" in emit:
        names.append(f"{module.name.lower()}_regs.docx")
    return names


def _output_subdir(input_path: Path) -> str:
    """One folder per input: strip ``.xlsx`` / ``.xlsm`` / ``.ir.json`` / ``.json``."""
    name = input_path.name
    lower = name.lower()
    for suffix in (".ir.json", ".xlsx", ".xlsm", ".json"):
        if lower.endswith(suffix):
            return name[: -len(suffix)]
    return input_path.stem


def _cmd_generate(args: argparse.Namespace) -> int:
    inputs = _resolve_inputs(args)
    multi = len(inputs) > 1
    if args.name is not None and multi:
        print("FAIL: --name requires a single input", file=sys.stderr)
        return 1

    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)
    emit = args.emit
    ipxact_vlnv = _ipxact_vlnv(args)
    exit_code = 0
    claimed: dict[str, str] = {}  # "stem/basename" → first input path

    for path in inputs:
        module, report = _load_one(args, path, multi=multi)
        _print_warnings(report.warnings)
        if report.errors:
            exit_code = 1
            print(f"FAIL: {len(report.errors)} error(s) in {path}", file=sys.stderr)
            for err in report.errors:
                print(f"  - {err}", file=sys.stderr)
            continue

        sub = _output_subdir(path)
        module_out = out_root / sub
        planned = [
            f"{sub}/{b}"
            for b in _planned_basenames(module, emit, bus_override=args.bus)
        ]
        collide = [b for b in planned if b in claimed]
        if collide:
            exit_code = 1
            for b in collide:
                print(
                    f"FAIL: output {b} from {path} collides with {claimed[b]} "
                    f"(same input stem → would overwrite)",
                    file=sys.stderr,
                )
            continue
        for b in planned:
            claimed[b] = str(path)

        module_out.mkdir(parents=True, exist_ok=True)
        for p in _emit_files(
            module,
            module_out,
            emit,
            bus_override=args.bus,
            ipxact_vlnv=ipxact_vlnv,
        ):
            print(f"Wrote {p}")

    return exit_code


def _cmd_check(args: argparse.Namespace) -> int:
    """Regenerate into a temp dir and diff against --golden (committed outputs)."""
    import tempfile

    inputs = _resolve_inputs(args)
    multi = len(inputs) > 1
    if args.name is not None and multi:
        print("FAIL: --name requires a single input", file=sys.stderr)
        return 1

    golden_dir = Path(args.golden)
    if not golden_dir.is_dir():
        print(f"FAIL: golden directory not found: {golden_dir}", file=sys.stderr)
        return 1

    emit = args.emit
    ipxact_vlnv = _ipxact_vlnv(args)
    exit_code = 0
    diffs = 0
    claimed: dict[str, str] = {}

    with tempfile.TemporaryDirectory(prefix="regtools-check-") as tmp:
        tmp_dir = Path(tmp)
        for path in inputs:
            module, report = _load_one(args, path, multi=multi)
            _print_warnings(report.warnings)
            if report.errors:
                exit_code = 1
                print(
                    f"FAIL: {len(report.errors)} error(s) in {path}",
                    file=sys.stderr,
                )
                for err in report.errors:
                    print(f"  - {err}", file=sys.stderr)
                continue

            planned = _planned_basenames(module, emit, bus_override=args.bus)
            collide = [b for b in planned if b in claimed]
            if collide:
                exit_code = 1
                for b in collide:
                    print(
                        f"FAIL: output {b} from {path} collides with {claimed[b]}",
                        file=sys.stderr,
                    )
                continue
            for b in planned:
                claimed[b] = str(path)

            generated = _emit_files(
                module,
                tmp_dir,
                emit,
                bus_override=args.bus,
                ipxact_vlnv=ipxact_vlnv,
            )
            for gen_path in generated:
                gold_path = golden_dir / gen_path.name
                if not gold_path.is_file():
                    exit_code = 1
                    diffs += 1
                    print(
                        f"FAIL: missing golden {gold_path} (from {path})",
                        file=sys.stderr,
                    )
                    continue
                # Binary artifacts (Word): existence + non-empty only.
                if gen_path.suffix.lower() == ".docx":
                    if gen_path.stat().st_size == 0 or gold_path.stat().st_size == 0:
                        exit_code = 1
                        diffs += 1
                        print(
                            f"FAIL: {gen_path.name} empty vs golden {gold_path}",
                            file=sys.stderr,
                        )
                    else:
                        print(f"OK: {gen_path.name} present (binary, not text-diffed)")
                    continue
                got = gen_path.read_text(encoding="utf-8")
                exp = gold_path.read_text(encoding="utf-8")
                if got != exp:
                    exit_code = 1
                    diffs += 1
                    print(
                        f"FAIL: {gen_path.name} differs from {gold_path}",
                        file=sys.stderr,
                    )
                else:
                    print(f"OK: {gen_path.name} matches golden")

    if exit_code == 0:
        print(f"OK: check passed ({len(inputs)} input(s))")
    else:
        print(f"FAIL: check found {diffs} mismatch(es)", file=sys.stderr)
    return exit_code

def _cmd_init_template(args: argparse.Namespace) -> int:
    """Write a starter Excel register sheet with column contract headers."""
    from openpyxl import Workbook

    from regtools.frontend.excel import EXCEL_HEADERS
    from regtools.frontend.normalize import suppress_number_stored_as_text

    out = Path(args.output)
    if out.exists() and not args.force:
        print(f"FAIL: {out} exists (use --force to overwrite)", file=sys.stderr)
        return 1

    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "regs"
    ws.append(list(EXCEL_HEADERS))
    # Example rows — addresses are HEX *text* (Excel number 400 → 0x400)
    ws.append(
        [
            "CTRL",
            "40050000",
            "0",
            "ENABLE",
            0,
            0,
            1,
            "RF_RW",
            "0",
            "Control",
            "Demo control register",
            "Enable bit",
            "",
            1,
        ]
    )
    ws.append(
        [
            "STATUS",
            "40050000",
            "4",
            "BUSY",
            0,
            0,
            1,
            "EXT_WT",
            "0",
            "Status",
            "Demo status / fabric-owned register",
            "Busy flag (writethrough)",
            "",
            1,
        ]
    )
    # Force text format on hex columns so Excel does not coerce 1C / 40050000.
    for row in (2, 3):
        for col in (2, 3, 9):  # BaseAddr, OffsetAddr, Freset
            ws.cell(row=row, column=col).number_format = "@"

    notes = wb.create_sheet("README")
    notes["A1"] = "regtools Excel authoring notes"
    notes["A3"] = "1. Prefer sheet name 'regs' (otherwise active sheet is used)."
    notes["A4"] = (
        "2. Addresses are HEX digit strings: Excel number 208 → 0x208 "
        "(NOT decimal 208). Prefer text cells like '40050000' or '0x40050000'."
    )
    notes["A5"] = "3. One row = one field; same RegsName rows must be contiguous."
    notes["A6"] = "4. Fields within a register must be ordered MSB → LSB (high bits first)."
    notes["A7"] = (
        "5. AccessType (required, seven names only): "
        "RF_RW, RF_WO, RF_W1C, RF_PULSE, RF_STICKY, EXT_STATUS, EXT_WT."
    )
    notes["A8"] = (
        "6. C header: W1C/sticky emit _Clr(val) (write-1-clear), not _Set."
    )
    notes["A9"] = (
        "7. Open column: if present, only rows with Open=1 are generated; "
        "Open=0/blank are skipped. If Open column is absent, all rows are included."
    )
    notes["A10"] = "8. See docs/EXCEL_AUTHORING.md and docs/PROJECT_SPEC.md."

    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    suppress_number_stored_as_text(
        out, sheet_title="regs", headers=list(EXCEL_HEADERS)
    )
    print(f"Wrote {out}")
    return 0


def _cmd_normalize(args: argparse.Namespace) -> int:
    """Apply consistent display styles; cell values are not changed."""
    from regtools.frontend.normalize import normalize_excel

    inputs = _resolve_inputs(args)
    xlsx = [
        p
        for p in inputs
        if p.suffix.lower() in {".xlsx", ".xlsm"} and not p.name.startswith("~$")
    ]
    skipped = [p for p in inputs if p not in xlsx]
    if args.output is not None and len(xlsx) != 1:
        print("FAIL: --output requires a single Excel input", file=sys.stderr)
        return 1
    if not xlsx:
        print("FAIL: no .xlsx/.xlsm inputs to normalize", file=sys.stderr)
        return 1

    exit_code = 0
    for path in skipped:
        print(f"SKIP: not Excel: {path}")
    for path in xlsx:
        dest = Path(args.output) if args.output else path
        try:
            report = normalize_excel(path, dest, dry_run=args.dry_run)
        except PermissionError:
            exit_code = 1
            print(
                f"FAIL: cannot write {dest} (close Excel if the file is open)",
                file=sys.stderr,
            )
            continue
        except (OSError, ValueError) as exc:
            exit_code = 1
            print(f"FAIL: {path}: {exc}", file=sys.stderr)
            continue
        tag = "DRY" if args.dry_run else "OK"
        where = dest if not args.dry_run else path
        print(f"{tag}: normalize {where}")
        for line in report.summary_lines():
            print(f"  {line}")
    return exit_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="regtools",
        description=(
            "Excel / IR JSON → Verilog / C-header / Verilog .vh / "
            "UVM RAL / SystemRDL / IP-XACT / Word handbook"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(p: argparse.ArgumentParser, *, multi_input: bool = True) -> None:
        if multi_input:
            p.add_argument(
                "inputs",
                nargs="+",
                help="Excel (.xlsx), IR (.json), directory, or glob",
            )
        else:
            p.add_argument(
                "inputs",
                nargs=1,
                help="Excel (.xlsx) or IR (.json) path",
            )
        p.add_argument(
            "--bus",
            type=_parse_bus,
            default=None,
            help=(
                "apb or ahb (Excel default: apb; IR JSON keeps file bus unless set). "
                "For --emit rtl, omit to write both *_apb_rf.v and *_ahb_rf.v; "
                "set this to emit only one bus"
            ),
        )
        p.add_argument(
            "--name",
            default=None,
            help="module name override (single input only; default: stem / IR name)",
        )
        p.add_argument(
            "--addr-width",
            type=int,
            default=None,
            dest="addr_width",
            help="decode address width in bits (default: 12, or value in IR JSON)",
        )

    p_val = sub.add_parser("validate", help="parse and validate Excel / IR")
    add_common(p_val)
    p_val.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="output format (default: text)",
    )
    p_val.set_defaults(func=_cmd_validate)

    p_dump = sub.add_parser("dump-ir", help="write canonical IR JSON")
    add_common(p_dump, multi_input=False)
    p_dump.add_argument("-o", "--output", default=None, help="output JSON path")
    p_dump.set_defaults(func=_cmd_dump_ir)

    p_gen = sub.add_parser(
        "generate",
        help=(
            "generate Verilog, C header, Verilog .vh, UVM RAL, "
            "SystemRDL, IP-XACT, and/or Word handbook"
        ),
    )
    add_common(p_gen)
    p_gen.add_argument("--out", default="out", help="output directory (default: out/)")
    p_gen.add_argument(
        "--emit",
        type=_parse_emit,
        default=_parse_emit("rtl,c-header,v-header,ral"),
        help=(
            "comma list: rtl,c-header,v-header,ral,systemrdl,ipxact,docx "
            "(default: rtl,c-header,v-header,ral)"
        ),
    )
    _add_ipxact_options(p_gen)
    p_gen.set_defaults(func=_cmd_generate)

    p_check = sub.add_parser(
        "check",
        help="regenerate and diff against a golden output directory",
    )
    add_common(p_check)
    p_check.add_argument(
        "--golden",
        required=True,
        help=(
            "directory of expected *_apb_rf.v / *_ahb_rf.v / *_regs.h / "
            "*_rf.vh / *_ral_pkg.sv / *.rdl / *.xml [/ *_regs.docx]"
        ),
    )
    p_check.add_argument(
        "--emit",
        type=_parse_emit,
        default=_parse_emit("rtl,c-header,v-header,ral"),
        help=(
            "comma list: rtl,c-header,v-header,ral,systemrdl,ipxact,docx "
            "(default: rtl,c-header,v-header,ral)"
        ),
    )
    _add_ipxact_options(p_check)
    p_check.set_defaults(func=_cmd_check)

    p_tpl = sub.add_parser(
        "init-template",
        help="write a starter Excel register workbook (column contract)",
    )
    p_tpl.add_argument(
        "-o",
        "--output",
        default="examples/template_regs.xlsx",
        help="output .xlsx path (default: examples/template_regs.xlsx)",
    )
    p_tpl.add_argument(
        "--force",
        action="store_true",
        help="overwrite existing file",
    )
    p_tpl.set_defaults(func=_cmd_init_template)

    p_norm = sub.add_parser(
        "normalize",
        help="unify Excel display; uppercase RegsName/Fname/Fregtitle",
    )
    p_norm.add_argument(
        "inputs",
        nargs="+",
        help="Excel (.xlsx/.xlsm), directory, or glob",
    )
    p_norm.add_argument(
        "-o",
        "--output",
        default=None,
        help="output .xlsx (single input only; default: overwrite in place)",
    )
    p_norm.add_argument(
        "--dry-run",
        action="store_true",
        help="print what would change; do not write",
    )
    p_norm.set_defaults(func=_cmd_normalize)

    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    raise SystemExit(args.func(args))


if __name__ == "__main__":
    main()
