# AGENTS.md

Guidance for AI coding agents and contributors working inside this repository.

## Project in one line

`regtools` compiles Excel / IR JSON register tables into APB / AHB-Lite / AXI4-Lite Verilog RTL, CMSIS-style C headers, Verilog `.vh` macros, a self-contained UVM 1.2 RAL package, SystemRDL/IP-XACT exports and a Word register handbook. Source lives in `src/regtools/`, tests in `tests/`, specification docs in `docs/`.

## Commands

```bash
pip install -e ".[dev]"
pytest -q
python -m regtools check examples/access_kinds.ir.json --golden tests/golden/access_kinds
python -m regtools generate examples/access_kinds.ir.json --out out
```

## Rules for changes

- **Do not hand-edit generated golden files** in `tests/golden/access_kinds/`. After an intentional output change, regenerate with:
  `python -m regtools generate examples/access_kinds.ir.json --out <tmp>` and copy the four outputs into `tests/golden/access_kinds/`.
- **Do not hand-edit generated sample outputs** under `out/`; regenerate them from examples.
- **Branding lives in `src/regtools/branding.py`**: project banner, version, repository URL, copyright and SPDX line. Keep all generated artifact headers using these constants; do not scatter new URLs or author strings elsewhere.
- **Excel contract is strict**: required columns and the seven `AccessType` names (`RF_RW`, `RF_WO`, `RF_W1C`, `RF_PULSE`, `RF_STICKY`, `EXT_STATUS`, `EXT_WT`) have no aliases. Update `docs/ACCESS_TYPES.md` first if the vocabulary ever changes.
- **RTL / C / `.vh` / `.docx` output changes must keep `pytest -q` and the golden `check` command green.**
- **Never commit secrets, tokens, local Excel data or generated `out/` / `dist/` artifacts.** Run `git status` before finishing.
- Keep README.md (Chinese default) and README.en.md (English) section structures mirrored when editing user-facing docs.
- Commit messages: concise imperative subject, e.g. `fix: reject overlapping bit ranges`, `docs: clarify AccessType mapping`.

## Where things live

- `src/regtools/models.py` — IR data model (`Module`, `Register`, `Field`, `AccessType`)
- `src/regtools/validate.py` — validation rules and source-row diagnostics
- `src/regtools/load.py` / `frontend/` — Excel and IR loading / normalization
- `src/regtools/backends/rtl/` — APB / AHB-Lite / AXI4-Lite RTL + `.vh` generators
- `src/regtools/backends/ral/` — UVM 1.2 RAL package generator (fixed APB/AHB-Lite/AXI4-Lite items + adapters)
- `src/regtools/backends/c_header.py` — C header generator
- `src/regtools/backends/docx/` — Word handbook generator
- `src/regtools/branding.py` — attribution banner used by every output
- `docs/PROJECT_SPEC.md` — full requirements and architecture
