#!/usr/bin/env python3
"""Run cocotb RTL smoke tests for generated APB, AHB-Lite and AXI4-Lite register files.

This script is intentionally separate from pytest collection: it needs cocotb
(>= 2.0) and a simulator (Icarus Verilog by default). CI runs it in the ``sim``
job after generating ``access_kinds_apb_rf.v`` / ``access_kinds_ahb_rf.v`` /
``access_kinds_axi4lite_rf.v``.

Example::

    python -m regtools generate examples/access_kinds.ir.json --out /tmp/out --emit rtl
    python -m regtools generate examples/access_kinds.ir.json --out /tmp/out --emit rtl --bus axi4-lite
    python tests/cocotb/run_smoke.py --rtl-dir /tmp/out/access_kinds
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def _read_results(results_file: Path) -> tuple[int, int]:
    if not results_file.is_file():
        raise RuntimeError(f"cocotb results file not found: {results_file}")
    root = ET.parse(results_file).getroot()
    tests = 0
    failed = 0
    for suite in root.findall("testsuite"):
        tests += int(suite.get("tests", "0"))
        failed += int(suite.get("failures", "0")) + int(suite.get("errors", "0"))
    return tests, failed


def _generate_rtl(dest: Path) -> Path:
    from regtools.backends.rtl import (
        generate_verilog,
        rtl_modules_for_emit,
        verilog_filename,
    )
    from regtools.load import load_module

    repo_root = Path(__file__).resolve().parents[2]
    example = repo_root / "examples" / "access_kinds.ir.json"
    module = load_module(example)
    dest.mkdir(parents=True, exist_ok=True)
    # Default emit = APB + AHB-Lite (unchanged); --bus axi4-lite adds AXI4-Lite.
    for bus in (None, "axi4-lite"):
        for rtl_module in rtl_modules_for_emit(module, bus):
            (dest / verilog_filename(rtl_module)).write_text(
                generate_verilog(rtl_module), encoding="utf-8"
            )
    return dest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rtl-dir",
        default=None,
        help=(
            "directory containing access_kinds_apb_rf.v, "
            "access_kinds_ahb_rf.v and access_kinds_axi4lite_rf.v "
            "(default: generate access_kinds.ir.json into a temporary directory)"
        ),
    )
    parser.add_argument(
        "--sim",
        default="icarus",
        help="cocotb simulator name (default: icarus)",
    )
    args = parser.parse_args(argv)

    from cocotb_tools.runner import get_runner

    tests_dir = Path(__file__).resolve().parent
    if str(tests_dir) not in sys.path:
        sys.path.insert(0, str(tests_dir))

    specs = [
        ("apb", "access_kinds_apb_rf", "access_kinds_apb_rf.v", "apb_tests"),
        ("ahb", "access_kinds_ahb_rf", "access_kinds_ahb_rf.v", "ahb_tests"),
        (
            "axi4lite",
            "access_kinds_axi4lite_rf",
            "access_kinds_axi4lite_rf.v",
            "axi_tests",
        ),
    ]

    total_tests = 0
    total_failed = 0
    with tempfile.TemporaryDirectory(prefix="regtools-cocotb-") as tmp:
        tmp_path = Path(tmp)
        rtl_dir = (
            Path(args.rtl_dir).resolve()
            if args.rtl_dir is not None
            else _generate_rtl(tmp_path / "rtl")
        )
        for label, top, filename, test_module in specs:
            source = rtl_dir / filename
            if not source.is_file():
                raise FileNotFoundError(f"missing generated RTL: {source}")
            build_dir = tmp_path / f"build_{label}"
            run_dir = tmp_path / f"run_{label}"
            run_dir.mkdir(parents=True, exist_ok=True)
            runner = get_runner(args.sim)
            print(f"[{label}] build {source.name} with {args.sim}", flush=True)
            runner.build(
                sources=[source],
                hdl_toplevel=top,
                build_dir=build_dir,
                always=True,
                timescale=("1ns", "1ps"),
            )
            print(f"[{label}] run cocotb module {test_module}", flush=True)
            results_file = runner.test(
                hdl_toplevel=top,
                test_module=test_module,
                test_dir=run_dir,
                build_dir=build_dir,
            )
            tests, failed = _read_results(Path(results_file))
            total_tests += tests
            total_failed += failed
            print(
                f"[{label}] {tests - failed}/{tests} tests passed"
                + (f" ({failed} failed)" if failed else ""),
                flush=True,
            )

    print(f"[cocotb] total {total_tests - total_failed}/{total_tests} passed")
    if total_tests == 0 or total_failed:
        print("FAIL: cocotb smoke tests failed or ran no tests", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
