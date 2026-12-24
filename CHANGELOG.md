# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.2.0] - 2026-12-24

### Added

- Full IP-XACT component export (`--emit ipxact`): `<name>.xml` now contains `memoryMaps` plus `model/ports`, `parameters` (`DW = data_width-1`, `AW = addr_width-1`, decimal strings) and `fileSets` (`rtl` fileSet referencing the matching `<name>_<bus>_rf.v` with `verilogSource`). Ports are derived from the shared RTL port builder (`build_bus_ports`, `build_logic_ports`, `build_module_ports`) for APB / AHB-Lite / AXI4-Lite so names, directions and widths match the generated RTL module port-for-port; `--bus` overrides both RTL and IP-XACT. Scalars omit `<vectors>` while vectors carry `<vector><left>/<right>`. MemoryMap addressing/range/access conventions are unchanged.
- IEEE 1685-2022 support: `generate` / `check` accept `--ipxact-version 2014|2022` (default `2014`; invalid values exit 2 via argparse). The 2022 output uses namespace `http://www.accellera.org/XMLSchema/IPXACT/1685-2022` and the official 2022 element structure (`bitWidth`/`volatile`/`resets` before `fieldAccessPolicies`, field access in `fieldAccessPolicies/fieldAccessPolicy`, register access in `accessPolicies/accessPolicy`). **CLI migration:** the old `--ipxact-version` VLNV-version override is renamed to `--ipxact-vlnv-version` (generate and check, default `1.0`); `--ipxact-version` now selects only the schema (`2014` or `2022`), so scripts that pass e.g. `--ipxact-version 1.2` must switch to `--ipxact-vlnv-version 1.2`.
- IP-XACT output for both 2014 and 2022 was validated locally against the official Accellera IEEE 1685-2014 / 1685-2022 XSDs across all examples, single-table and multi-block workbooks, APB / AHB-Lite / AXI4-Lite and VLNV overrides; multi-block workbooks emit a full component per block. Tests cover port parity with RTL, DW/AW parameters, fileSets, 2022 structure, invalid `--ipxact-version` exit code 2 and deterministic 2014 output; golden `tests/golden/access_kinds/access_kinds.xml` is updated to the full component.
- Real UVM 1.2 compile/elaboration smoke: `tests/uvm/ral_compile_tb.sv` imports real `uvm_pkg` + generated `access_kinds_ral_pkg`, factory-creates `access_kinds_reg_block`, every generated register class and the APB/AHB-Lite/AXI4-Lite bus items/adapters, and calls `build()`/`reg2bus()`/`bus2reg()` so the real UVM 1.2 type system checks all generated classes, macros and method signatures. New CI job `uvm-compile` (ubuntu-latest) downloads the official Accellera UVM 1.2 tarball pinned by SHA256 `502a2e605ce552bfd9767803c7e99a053715b00f7a9c4c511c3fbfddfb30157c`, generates `access_kinds_ral_pkg.sv`, and runs `scripts/uvm_compile_smoke.sh`: Verilator 5.032 (apt) is attempted first and fails on unmodified UVM 1.2 sources (preprocessor/parser errors), then pinned slang v12.3 (SHA256 `d16ef7267ef8d540b9dff5462acb7def3b445f3dc0d7f3d011fbf5c6f3cb6404`) compiles/elaborates UVM 1.2 + generated RAL + harness with `Build succeeded: 0 errors` and top level `ral_compile_tb`. This is a compile/elaboration smoke only, not a full UVM simulation regression; no UVM stub is used and the UVM source is not committed. `test`, `sim` and `uvm-compile` are configured as required status checks in main branch protection.
- AXI4-Lite register-file RTL backend (`--bus axi4-lite`, aliases `axi4lite`, `axil`, `axi-lite`): generates `<name>_axi4lite_rf.v` (module `<name>_axi4lite_rf`) with `aclk`/`aresetn`, AW/W/B/AR/R channels, conservative single-outstanding write (AW/W accepted independently in any order and latched, one write commit using `wstrb` byte lanes, `bvalid`/`bresp=OKAY` held until `bready`, no new AW/W while `bvalid`), read (`rvalid`/`rdata`/`rresp=OKAY` held until `rready`, no new AR while `rvalid`), word-aligned address decode, reserved-address read-0/ignore-write, and existing logic/EXT_WT `*_sel`/`*_wen`/`*_wrdata` semantics. Default `--emit rtl` output remains APB + AHB-Lite only (golden unchanged); `--bus axi4-lite` emits only the AXI4-Lite variant.
- `BusType.AXI4LITE` (`axi4lite`) with alias-aware `BusType.parse`; CLI `_parse_bus`, load/validate paths and C header bus branches cover AXI4-Lite.
- AXI4-Lite bus item and adapter in every RAL package: `<name>_axi4lite_bus_item` (`addr`/`data`/`write`/`strb`, strb fixed `4'hF` on writes and `4'h0` on reads) and `<name>_axi4lite_adapter` (`supports_byte_enable = 0`, `provides_responses = 0`, word-only), alongside the fixed APB and AHB-Lite adapters.
- cocotb AXI4-Lite RTL tests (`tests/cocotb/axi_tests.py`, 6 cases) covering reset/idle state, word read/write, AW-before-W / W-before-AW / simultaneous arrival, WSTRB byte lanes, B/R backpressure and no new requests during `bvalid`, word-aligned byte addresses, reserved addresses, and all seven AccessType behaviors. `tests/cocotb/run_smoke.py` and the CI `sim` job now generate APB + AHB-Lite + AXI4-Lite RTL and run 14 cocotb tests (5 APB + 3 AHB-Lite + 6 AXI4-Lite).
- `tests/test_axi4lite_backend.py` and golden `tests/golden/access_kinds/access_kinds_axi4lite_rf.v`; RAL golden/tests updated for the three-adapter package.

### Changed

- IP-XACT default VLNV `name` now equals the generated RTL module name `<name>_<bus>_rf` (e.g. `access_kinds_apb_rf` by default, `access_kinds_ahb_rf` with `--bus ahb`, `access_kinds_axi4lite_rf` with `--bus axi4-lite`) so autointeg can match the component name to the RTL module; `--ipxact-name` still overrides it, and memoryMap addressBlock/register names are unchanged. Golden `tests/golden/access_kinds/access_kinds.xml`, IP-XACT tests and README/README.en/llms/EXCEL_AUTHORING docs updated accordingly.
- Package version bumped to `1.2.0` in `pyproject.toml`, `regtools.__version__`, generated file banners/goldens, README/README.en release badge and wheel links, `llms.txt`/`llms.zh-CN.txt` install links and release metadata.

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

[Unreleased]: https://github.com/Zhangfan-io/regtools/compare/v1.2.0...HEAD
[1.2.0]: https://github.com/Zhangfan-io/regtools/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/Zhangfan-io/regtools/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/Zhangfan-io/regtools/releases/tag/v1.0.0
