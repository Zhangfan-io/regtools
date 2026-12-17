"""CLI, load helpers, golden check, and optional RTL lint smoke."""

from __future__ import annotations

import json
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from regtools.cli import main
from regtools.load import expand_inputs, load_module
from regtools.models import BusType, Field, HwAccess, Module, Register, SwAccess
from regtools.validate import validate_report

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
GOLDEN = ROOT / "tests" / "golden"


def _run_cli(argv: list[str]) -> None:
    try:
        main(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        if code != 0:
            raise AssertionError(f"cli exited {code}: {argv}") from exc


def test_expand_inputs_glob_and_dir(tmp_path: Path) -> None:
    a = tmp_path / "a.xlsx"
    b = tmp_path / "b.json"
    a.write_bytes(b"PK\x03\x04")  # not a real xlsx; expand only lists paths
    b.write_text("{}", encoding="utf-8")
    paths = expand_inputs([str(tmp_path / "*.json")])
    assert paths == [b]
    paths2 = expand_inputs([tmp_path])
    assert set(paths2) == {a, b}


def test_load_module_json_and_addr_width(tmp_path: Path) -> None:
    mod = Module(
        name="demo",
        bus=BusType.AHB,
        addr_width=12,
        registers=[
            Register(
                name="R0",
                base_addr=0,
                offset=0,
                fields=[
                    Field(
                        name="A",
                        msb=0,
                        lsb=0,
                        width=1,
                        sw_access=SwAccess.WR,
                        hw_access=HwAccess.R,
                        reset="0",
                        source_row=3,
                    )
                ],
            )
        ],
    )
    path = tmp_path / "demo.ir.json"
    path.write_text(json.dumps(mod.to_dict()), encoding="utf-8")
    loaded = load_module(path, addr_width=16)
    assert loaded.bus == BusType.AHB
    assert loaded.addr_width == 16
    assert loaded.registers[0].fields[0].source_row == 3


def test_validate_json_format(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ir = EXAMPLES / "access_kinds.ir.json"
    if not ir.is_file():
        pytest.skip("examples missing")
    _run_cli(
        [
            "validate",
            str(ir),
            "--format",
            "json",
        ]
    )
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert out["results"][0]["module"] == "access_kinds"


def test_source_row_in_validation_errors() -> None:
    mod = Module(
        name="demo",
        bus=BusType.APB,
        registers=[
            Register(
                name="R0",
                base_addr=0,
                offset=0,
                fields=[
                    Field(
                        name="HI",
                        msb=3,
                        lsb=0,
                        width=4,
                        sw_access=SwAccess.WR,
                        hw_access=HwAccess.R,
                        reset="0",
                        source_row=10,
                    ),
                    Field(
                        name="LO",
                        msb=7,
                        lsb=4,
                        width=4,
                        sw_access=SwAccess.WR,
                        hw_access=HwAccess.R,
                        reset="0",
                        source_row=11,
                    ),
                ],
            )
        ],
    )
    report = validate_report(mod)
    assert any("Excel row 11" in e for e in report.errors)


def test_generate_from_ir_json(tmp_path: Path) -> None:
    xlsx = EXAMPLES / "SRAMC_registers.xlsx"
    if not xlsx.is_file():
        pytest.skip("examples missing")
    ir = tmp_path / "sramc.ir.json"
    out = tmp_path / "out"
    _run_cli(
        [
            "dump-ir",
            str(xlsx),
            "--name",
            "sramc",
            "-o",
            str(ir),
        ]
    )
    _run_cli(
        [
            "generate",
            str(ir),
            "--out",
            str(out),
            "--emit",
            "rtl,c-header",
        ]
    )
    # Each input gets out/<stem>/
    assert (out / "sramc" / "sramc_apb_rf.v").is_file()
    assert (out / "sramc" / "sramc_ahb_rf.v").is_file()
    assert (out / "sramc" / "sramc_regs.h").is_file()


def test_generate_bus_flag_emits_one_rtl(tmp_path: Path) -> None:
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
            "rtl",
            "--bus",
            "ahb",
        ]
    )
    stem = "access_kinds"
    assert (out / stem / "access_kinds_ahb_rf.v").is_file()
    assert not (out / stem / "access_kinds_apb_rf.v").is_file()


def test_generate_separates_by_input_stem(tmp_path: Path) -> None:
    """Different Excel/IR stems → different out subfolders (even if module name matches)."""
    payload = {
        "name": "same",
        "bus": "apb",
        "data_width": 32,
        "addr_width": 12,
        "registers": [
            {
                "name": "R0",
                "base_addr": 0,
                "offset": 0,
                "title": None,
                "description": None,
                "fields": [
                    {
                        "name": "A",
                        "msb": 0,
                        "lsb": 0,
                        "width": 1,
                        "sw_access": "WR",
                        "hw_access": "R",
                        "reset": "0",
                        "function": None,
                        "description": None,
                    }
                ],
            }
        ],
    }
    ir_a = tmp_path / "ip_a.ir.json"
    ir_b = tmp_path / "ip_b.ir.json"
    ir_a.write_text(json.dumps(payload), encoding="utf-8")
    ir_b.write_text(json.dumps(payload), encoding="utf-8")
    out = tmp_path / "out"
    _run_cli(
        [
            "generate",
            str(ir_a),
            str(ir_b),
            "--out",
            str(out),
            "--emit",
            "rtl",
        ]
    )
    assert (out / "ip_a" / "same_apb_rf.v").is_file()
    assert (out / "ip_a" / "same_ahb_rf.v").is_file()
    assert (out / "ip_b" / "same_apb_rf.v").is_file()
    assert (out / "ip_b" / "same_ahb_rf.v").is_file()


def test_generate_rejects_same_stem_collision(tmp_path: Path) -> None:
    """Two inputs that share the same file stem must not overwrite."""
    d1 = tmp_path / "d1"
    d2 = tmp_path / "d2"
    d1.mkdir()
    d2.mkdir()
    payload = {
        "name": "mod",
        "bus": "apb",
        "data_width": 32,
        "addr_width": 12,
        "registers": [
            {
                "name": "R0",
                "base_addr": 0,
                "offset": 0,
                "title": None,
                "description": None,
                "fields": [
                    {
                        "name": "A",
                        "msb": 0,
                        "lsb": 0,
                        "width": 1,
                        "sw_access": "WR",
                        "hw_access": "R",
                        "reset": "0",
                        "function": None,
                        "description": None,
                    }
                ],
            }
        ],
    }
    ir_a = d1 / "dup.ir.json"
    ir_b = d2 / "dup.ir.json"
    ir_a.write_text(json.dumps(payload), encoding="utf-8")
    ir_b.write_text(json.dumps(payload), encoding="utf-8")
    out = tmp_path / "out"
    with pytest.raises(AssertionError, match="cli exited"):
        _run_cli(
            [
                "generate",
                str(ir_a),
                str(ir_b),
                "--out",
                str(out),
                "--emit",
                "rtl",
            ]
        )


@pytest.mark.parametrize(
    "stem,src,name",
    [
        ("access_kinds", "access_kinds.ir.json", "access_kinds"),
    ],
)
def test_golden_examples(stem: str, src: str, name: str) -> None:
    path = EXAMPLES / src
    if not path.is_file():
        pytest.skip("examples missing")
    gold = GOLDEN / stem
    if not gold.is_dir():
        pytest.skip(f"golden missing: {gold}")
    argv = ["check", str(path), "--golden", str(gold)]
    # IR JSON already has module name; Excel needs --name
    if path.suffix.lower() in {".xlsx", ".xlsm"}:
        argv.extend(["--name", name])
    _run_cli(argv)


def test_init_template(tmp_path: Path) -> None:
    out = tmp_path / "template_regs.xlsx"
    _run_cli(["init-template", "-o", str(out)])
    assert out.is_file()
    mod = load_module(out, module_name="tpl")
    assert len(mod.registers) == 2
    with zipfile.ZipFile(out) as zf:
        xml = b"".join(zf.read(n) for n in zf.namelist() if n.endswith(".xml"))
    assert b'numberStoredAsText="1"' in xml


@pytest.mark.skipif(
    not shutil.which("verilator") and not shutil.which("iverilog"),
    reason="verilator/iverilog not installed",
)
@pytest.mark.parametrize(
    "stem,xlsx,name",
    [
        ("rcc", "rcc_full.xlsx", "rcc"),
        ("sramc", "SRAMC_registers.xlsx", "sramc"),
    ],
)
def test_rtl_lint_smoke(stem: str, xlsx: str, name: str, tmp_path: Path) -> None:
    path = EXAMPLES / xlsx
    if not path.is_file():
        pytest.skip("examples missing")
    out = tmp_path / "out"
    _run_cli(["generate", str(path), "--name", name, "--out", str(out), "--emit", "rtl"])
    vfile = out / path.stem / f"{name}_apb_rf.v"
    if shutil.which("verilator"):
        proc = subprocess.run(
            ["verilator", "--lint-only", "-Wall", str(vfile)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr + proc.stdout
    else:
        proc = subprocess.run(
            ["iverilog", "-t", "null", str(vfile)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr + proc.stdout
