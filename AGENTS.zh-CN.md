# AGENTS.zh-CN.md

给在本仓库中工作的 AI 代码代理与贡献者的中文说明。

## 一句话定位

`regtools` 将 Excel / IR JSON 寄存器表编译为 APB / AHB-Lite / AXI4-Lite Verilog RTL、CMSIS 风格 C 头文件、Verilog `.vh` 宏、自包含 UVM 1.2 RAL package、SystemRDL/IP-XACT 导出与 Word 寄存器手册。源码在 `src/regtools/`，测试在 `tests/`，规范文档在 `docs/`。

## 常用命令

```bash
pip install -e ".[dev]"
pytest -q
python -m regtools check examples/access_kinds.ir.json --golden tests/golden/access_kinds
python -m regtools generate examples/access_kinds.ir.json --out out
```

## 修改规则

- **不要手改 golden 快照** `tests/golden/access_kinds/`。如果是有意修改输出，请用 `python -m regtools generate examples/access_kinds.ir.json --out <临时目录>` 重新生成后，把四个输出文件复制进去。
- **不要手改示例输出** `out/` 下的生成文件，应通过示例重新生成。
- **署名集中在 `src/regtools/branding.py`**：项目版本、仓库地址、版权与 SPDX 行。所有生成物文件头必须引用这些常量，不要在其它地方散落新的作者名或 URL。
- **Excel 契约严格**：必填列与七种 `AccessType`（`RF_RW`、`RF_WO`、`RF_W1C`、`RF_PULSE`、`RF_STICKY`、`EXT_STATUS`、`EXT_WT`）不允许别名；如需调整，先更新 `docs/ACCESS_TYPES.md`。
- **改 RTL / C 头 / `.vh` / `.docx` 后必须保证 `pytest -q` 与 golden `check` 全部通过。**
- **禁止提交密钥、Token、本地 Excel 数据或 `out/` / `dist/` 生成物**，结束前检查 `git status`。
- 修改用户文档时保持 `README.md`（中文主文档）与 `README.en.md`（英文）章节结构镜像。
- 提交信息使用简洁的祈使式主题，例如 `fix: reject overlapping bit ranges`、`docs: clarify AccessType mapping`。

## 目录导航

- `src/regtools/models.py` — IR 数据模型（`Module`、`Register`、`Field`、`AccessType`）
- `src/regtools/validate.py` — 校验规则与源行定位
- `src/regtools/load.py` / `frontend/` — Excel / IR 加载与规范化
- `src/regtools/backends/rtl/` — APB / AHB-Lite / AXI4-Lite RTL 与 `.vh` 生成
- `src/regtools/backends/ral/` — UVM 1.2 RAL package 生成（固定三套 APB/AHB-Lite/AXI4-Lite item 与 adapter）
- `src/regtools/backends/c_header.py` — C 头文件生成
- `src/regtools/backends/docx/` — Word 寄存器手册生成
- `src/regtools/branding.py` — 所有生成物共用的署名常量
- `docs/PROJECT_SPEC.md` — 完整需求与架构
