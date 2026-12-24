# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.0] - 2026-12-24

### Added

- UVM 1.2 RAL output (`<name>_ral_pkg.sv`): one `uvm_reg` class per register, one `uvm_reg_block`, and self-contained APB and AHB-Lite bus items/adapters; `--emit ral` is now included in the default emit set.
- SystemRDL 2.0 export (`--emit systemrdl`, `<name>.rdl`) with AccessType mapping and BaseAddr-aware relative offsets (nested addrmaps for multi-BaseAddr modules).
- IP-XACT 2014 component/memoryMap export (`--emit ipxact`, `<name>.xml`) with default VLNV `zhangfan.io` / `autointeg` / `<module>` / `1.0` and CLI overrides for all VLNV fields.
- cocotb RTL smoke tests for generated APB and AHB-Lite RTL under `tests/cocotb/` (5 APB + 3 AHB-Lite) plus a GitHub Actions `sim` job running Icarus Verilog and cocotb on Ubuntu.
- Multi-block Excel workbooks: `readme` sheet (`BLOCK`, `OFFSET`, `RANGE`) plus one regs-contract sheet per block, non-overlapping block range checks, per-block `Module` outputs at `out/<workbook_stem>/<block_lower>/`, per-block `validate` summaries, JSON-array `dump-ir`, per-block `check --golden DIR/<block_lower>/<file>`, and the `examples/soc_multiblock.xlsx` sample.
- Register arrays via Excel front-end expansion: optional `Count` / `Stride` columns and `{n}` in `RegsName` expand to ordinary `NAME0..NAME{N-1}` registers for all backends, with `Fregtitle` / `Fregdescription` `{n}` templating and the `examples/array_demo.xlsx` sample.
- Automatic Gitee Release asset sync: the tag publish workflow uploads `dist/*` (wheel + sdist) to the Gitee release with `scripts/sync_gitee_release.py` when `GITEE_TOKEN` is configured; uploads are idempotent and existing assets are skipped. Without `GITEE_TOKEN` the step is skipped.

### Fixed

- AHB-Lite byte and halfword accesses at non-zero byte offsets inside a 32-bit register: `HADDR[1:0]` now selects byte lanes while register selection uses the word-aligned address (`haddr & word mask`), so upper-lane reads/writes no longer miss the register.

### Changed

- Default `--emit` is now `rtl,c-header,v-header,ral` (`docx`, `systemrdl` and `ipxact` remain opt-in).
- CI adds the cocotb `sim` job and multi-block/array example smoke coverage.
- Documentation updated across README (Chinese/English), `llms.txt`, `llms.zh-CN.txt`, `docs/EXCEL_AUTHORING.md` and `docs/PROJECT_SPEC.md`.
- Package version bumped to `1.1.0` in `pyproject.toml`, `regtools.__version__`, generated file banners and release metadata.

## [1.0.0] - 2026-12-18

### Added

- Initial release: Excel (`.xlsx` / `.xlsm`) and canonical IR JSON to validated Module IR; APB / AHB-Lite register-file Verilog RTL; CMSIS-style C header; Verilog `.vh` fanout port macros; Chinese Word register handbook; `validate`, `generate`, `check`, `dump-ir`, `init-template` and `normalize` commands.

[1.1.0]: https://github.com/Zhangfan-io/regtools/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/Zhangfan-io/regtools/releases/tag/v1.0.0
