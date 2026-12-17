"""Load Module IR from Excel or canonical IR JSON; expand CLI path inputs."""

from __future__ import annotations

import json
from pathlib import Path

from regtools.frontend.excel import load_excel
from regtools.models import BusType, Module

_EXCEL_SUFFIXES = {".xlsx", ".xlsm"}
_IR_SUFFIXES = {".json"}


def load_module(
    path: str | Path,
    *,
    bus: str | BusType | None = None,
    module_name: str | None = None,
    addr_width: int | None = None,
) -> Module:
    """Load a ``Module`` from ``.xlsx`` / ``.xlsm`` or IR ``.json``.

    For Excel, ``bus`` defaults to APB when omitted. For JSON, ``bus`` /
    ``module_name`` only override file contents when explicitly provided.
    ``addr_width`` always overrides when set.
    """
    excel_path = Path(path)
    if not excel_path.is_file():
        raise FileNotFoundError(f"input not found: {excel_path}")

    suffix = excel_path.suffix.lower()
    if suffix in _EXCEL_SUFFIXES:
        bus_arg: str | BusType = bus if bus is not None else BusType.APB
        module = load_excel(excel_path, module_name=module_name, bus=bus_arg)
    elif suffix in _IR_SUFFIXES:
        data = json.loads(excel_path.read_text(encoding="utf-8"))
        module = Module.from_dict(data)
        if module_name is not None:
            module.name = module_name
        if bus is not None:
            module.bus = BusType.parse(bus)
    else:
        raise ValueError(
            f"unsupported input type {excel_path.suffix!r} "
            f"(use .xlsx/.xlsm or .json): {excel_path}"
        )

    if addr_width is not None:
        module.addr_width = addr_width
    return module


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
