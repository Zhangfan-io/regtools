"""Load Module IR from Excel or canonical IR JSON; expand CLI path inputs."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from regtools.frontend.excel import load_excel
from regtools.frontend.multiblock import (
    MultiBlockEntry,
    is_multiblock_workbook,
    load_multiblock_workbook,
)
from regtools.models import BusType, Module

_EXCEL_SUFFIXES = {".xlsx", ".xlsm"}
_IR_SUFFIXES = {".json"}


@dataclass
class LoadedInput:
    """One CLI/library input; multi-block workbooks yield several modules."""

    modules: list[Module] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    multi_block: bool = False
    blocks: list[MultiBlockEntry] = field(default_factory=list)


def load_input(
    path: str | Path,
    *,
    bus: str | BusType | None = None,
    module_name: str | None = None,
    addr_width: int | None = None,
) -> LoadedInput:
    """Load one path as a single Module or a multi-block workbook result.

    - Single-table Excel / IR JSON: ``modules == [module]``.
    - Multi-block Excel (``readme`` + block sheets): one Module per readme
      block; content errors are collected in ``errors`` instead of raising.
    - ``bus`` defaults to APB for Excel and preserves file contents for JSON.
    - ``addr_width`` overrides every loaded module when set.
    - ``module_name`` is only valid for single-module inputs.
    """
    input_path = Path(path)
    if not input_path.is_file():
        raise FileNotFoundError(f"input not found: {input_path}")

    suffix = input_path.suffix.lower()
    if suffix in _EXCEL_SUFFIXES:
        bus_arg: str | BusType = bus if bus is not None else BusType.APB
        if is_multiblock_workbook(input_path):
            if module_name is not None:
                raise ValueError(
                    "--name is not supported for multi-block workbooks "
                    "(module names come from readme BLOCK)"
                )
            result = load_multiblock_workbook(input_path, bus=bus_arg)
            if addr_width is not None:
                for module in result.modules:
                    module.addr_width = addr_width
            return LoadedInput(
                modules=result.modules,
                errors=list(result.errors),
                warnings=list(result.warnings),
                multi_block=True,
                blocks=list(result.entries),
            )
        module = load_excel(input_path, module_name=module_name, bus=bus_arg)
        if addr_width is not None:
            module.addr_width = addr_width
        return LoadedInput(modules=[module])

    if suffix in _IR_SUFFIXES:
        data = json.loads(input_path.read_text(encoding="utf-8"))
        module = Module.from_dict(data)
        if module_name is not None:
            module.name = module_name
        if bus is not None:
            module.bus = BusType.parse(bus)
        if addr_width is not None:
            module.addr_width = addr_width
        return LoadedInput(modules=[module])

    raise ValueError(
        f"unsupported input type {input_path.suffix!r} "
        f"(use .xlsx/.xlsm or .json): {input_path}"
    )


def load_modules(
    path: str | Path,
    *,
    bus: str | BusType | None = None,
    module_name: str | None = None,
    addr_width: int | None = None,
) -> list[Module]:
    """Load all Modules from a single-table or multi-block input.

    Raises ``ValueError`` if the multi-block workbook has structural errors.
    """
    loaded = load_input(
        path, bus=bus, module_name=module_name, addr_width=addr_width
    )
    if loaded.errors:
        raise ValueError(
            "multi-block workbook has errors:\n"
            + "\n".join(f"  - {e}" for e in loaded.errors)
        )
    return loaded.modules


def load_module(
    path: str | Path,
    *,
    bus: str | BusType | None = None,
    module_name: str | None = None,
    addr_width: int | None = None,
) -> Module:
    """Load a single Module from ``.xlsx`` / ``.xlsm`` or IR ``.json``.

    For Excel, ``bus`` defaults to APB when omitted. For JSON, ``bus`` /
    ``module_name`` only override file contents when explicitly provided.
    ``addr_width`` always overrides when set. Multi-block workbooks are
    rejected here; use :func:`load_modules` / :func:`load_input`.
    """
    loaded = load_input(
        path, bus=bus, module_name=module_name, addr_width=addr_width
    )
    if loaded.multi_block:
        raise ValueError(
            "multi-block workbook contains multiple blocks; "
            "use load_modules()/load_input() or the regtools CLI"
        )
    if loaded.errors:
        raise ValueError(
            "input has errors:\n" + "\n".join(f"  - {e}" for e in loaded.errors)
        )
    return loaded.modules[0]


def expand_inputs(paths: list[str | Path]) -> list[Path]:
    """Expand CLI paths: globs, directories (``*.xlsx`` + ``*.json``), and files."""
    out: list[Path] = []
    seen: set[Path] = set()

    def _add(m: Path) -> None:
        # Skip Excel lock/temp files (``~$foo.xlsx``) opened in Excel.
        if m.name.startswith("~$"):
            return
        if not m.is_file():
            return
        key = m.resolve()
        if key not in seen:
            seen.add(key)
            out.append(m)

    for raw in paths:
        p = Path(raw)
        # Explicit glob characters in the string (Windows shells often do not expand)
        if any(ch in str(raw) for ch in "*?[]"):
            parent = p.parent if str(p.parent) != "" else Path(".")
            pattern = p.name
            matches = sorted(parent.glob(pattern))
            if not matches:
                raise FileNotFoundError(f"glob matched no files: {raw}")
            for m in matches:
                _add(m)
            continue

        if p.is_dir():
            found = sorted(
                [
                    *p.glob("*.xlsx"),
                    *p.glob("*.xlsm"),
                    *p.glob("*.json"),
                ]
            )
            usable = [m for m in found if m.is_file() and not m.name.startswith("~$")]
            if not usable:
                raise FileNotFoundError(f"directory has no .xlsx/.json inputs: {p}")
            for m in usable:
                _add(m)
            continue

        if not p.exists():
            raise FileNotFoundError(f"input not found: {p}")
        _add(p)

    return out
