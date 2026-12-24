# Excel 作者约定（regtools）

完整列契约见 [`PROJECT_SPEC.md`](./PROJECT_SPEC.md) §1.4。

## 快速开始

```bash
python -m regtools init-template -o examples/template_regs.xlsx
```

- sheet **`regs`**：规范表头 + `RF_RW` / `EXT_WT` 示例行
- sheet **`README`**：备忘

## 必填列

`RegsName, BaseAddr, OffsetAddr, Fname, Fstart, Fend, Fwidth, AccessType, Freset`

可选：`Fregtitle, Fregdescription, Ffunction, Fdescription, Open`

## AccessType 准则

**只填下列七名**（与 C/Verilog 注释、代码枚举完全一致；无别名、无 `Fstype`/`Fhtype`）：

`RF_RW` · `RF_WO` · `RF_W1C` · `RF_PULSE` · `RF_STICKY` · `EXT_STATUS` · `EXT_WT`

完整准则见 [`ACCESS_TYPES.md`](./ACCESS_TYPES.md)「命名准则」。

Word 手册「读写」列会映射成 `R/W` / `R/W*` / `R` / `W1C` / `W`（见同文档「显示映射」）；**Excel 里仍只填七名**，不要填手册短名。

## 地址

按 **hex 数字串** 解析。Excel 数字 `208` → `0x208`。建议用文本单元格。

## 行模型

- 一行一个字段；同名 `RegsName` 必须连续；MSB → LSB
- 有 `Open` 列时仅 `Open=1` 生成；无则全部收录

## 多 block 工作簿（可选，向后兼容单表）

除了单表 `regs` 工作簿，还支持一个 SoC 工作簿包含多个寄存器 block：

- `readme` 工作表：必填列 `BLOCK`、`OFFSET`、`RANGE`，一行一个 block；`OFFSET`/`RANGE` 按 hex 数字串解析（与地址规则相同，建议文本单元格）。`OFFSET ~ OFFSET+RANGE-1`（字节）为 block 地址区间，**block 之间不能重叠**；`RANGE` 必须大于 0。
- 每个 block 一个工作表，**sheet 名 = `BLOCK`**，沿用现有 `regs` 列契约（`RegsName/OffsetAddr/Fname/Fstart/Fend/Fwidth/AccessType/Freset` + 可选列，`Open` 语义相同）。
- `BaseAddr` 列在 block 表中**可省略**（也允许单元格留空），省略时取 readme 的 `OFFSET`；如果填了则必须等于 readme 的 `OFFSET`，否则报错并定位到 `Sheet '<BLOCK>' row N`。
- `OffsetAddr` 仍为相对 block 基址的偏移；每条寄存器（32 位字）必须完整落在 `[0, RANGE)` 内：`0 <= OffsetAddr` 且 `OffsetAddr + 4 <= RANGE`。
- `BLOCK` 去除首尾空白后作为 sheet 名查找；规范化规则为：非 `[A-Za-z0-9_]` 字符替换为 `_`，数字开头补 `_`，大小写保留；规范化结果作为 `Module.name` 与输出子目录名（小写）。`BLOCK` 重复（不区分大小写）、规范化后重名、缺 sheet、block 地址区间重叠、偏移越界等都会报错，错误消息带 `Sheet '<sheet>' row N`。
- 工作簿同时含 `regs` 和 `readme` 时仍按旧单表格式处理（`regs` 优先），保证单表 100% 向后兼容。
- 示例：`examples/soc_multiblock.xlsx`（`sys_cfg` / `sys_status` / `sys_irq`，含地址空洞，覆盖七种 AccessType）。

```bash
python -m regtools validate examples/soc_multiblock.xlsx
python -m regtools generate examples/soc_multiblock.xlsx --out out
# → out/soc_multiblock/sys_cfg/...  out/soc_multiblock/sys_status/...  out/soc_multiblock/sys_irq/...
python -m regtools dump-ir examples/soc_multiblock.xlsx -o soc_blocks.ir.json   # JSON 数组，每 block 一个 Module
python -m regtools check examples/soc_multiblock.xlsx --golden <golden_dir>    # <golden_dir>/<block_lower>/<file>
```

- `generate` 的 `--emit`、`--bus`、`--addr-width`、IP-XACT VLNV 选项对所有 block 生效；`--name` 不适用于多 block（block 名来自 readme），会显式报错。
- 任一 block 或 readme 结构校验有错时，`validate` 汇总报错并 exit 1；`generate` / `check` 对该工作簿整体失败，不写出部分 block 产物。
- `validate` 逐 block 校验，并输出 block 数 / 寄存器数 / 字段数 / 错误警告数汇总；所有 block 的寄存器绝对地址、位域、关键字等仍走 `validate_report`，诊断带 `Sheet '<BLOCK>':` 前缀。
- `check --golden DIR` 对多 block 按 `DIR/<block_lower>/<filename>` 逐 block 对比（单表仍是 `DIR/<filename>`）。
- `normalize` 暂不支持多 block 工作簿，会显式报错。

## 归一化（显示格式）

AI 改表后内容一般是对的，只是列宽、行高、字体不统一。`normalize` 调显示，并把 `RegsName` / `Fname` / `Fregtitle` **强制大写**：

```bash
python -m regtools normalize excel/foo.xlsx
python -m regtools normalize excel/foo.xlsx -o excel/foo_styled.xlsx
python -m regtools normalize excel --dry-run
```

- 微软雅黑 11、表头深蓝白字冻结、细边框
- 列宽、行高（说明列按已有换行和列宽折行估算加高）
- 相邻寄存器整块浅蓝 / 白色交替，方便扫表
- `RegsName` / `Fname` / `Fregtitle` 强制大写；其它列（地址、说明、顺序）不改
- `BaseAddr` / `OffsetAddr` / `Freset` 保持文本（才能写 `1C` 这类 hex），并关掉 Excel「数字存成文本」绿三角

Excel 打开着的文件写不进去，先关掉再跑。

## Ffunction / Fdescription → Word

这两列是手册文案，不进 Verilog。加载时只 `strip` 首尾空白，**单元格内部换行会原样进 IR**。

| Excel 列 | 写什么 | Word 位域说明表 | C 头 |
|----------|--------|-----------------|------|
| `Ffunction` | 一行短语，不要换行 | **功能**列；空则回退 `Fname` | 字段注释首选 |
| `Fdescription` | 字段详述；取值用 Alt+Enter 换行 | **说明**列；每个换行一段 | 仅当没有 `Ffunction` 时用，且换行压成空格 |
| `Fregtitle` / `Fregdescription` | 只填该寄存器**首行** | 章节标题 / 位图上方段落；一览表「说明」用 title，否则用 description | 寄存器注释用 title |

说明列约定（内容多时）：

```
Ffunction:    Operating mode
Fdescription: 0：Idle
              1：Run
              2：Sleep
```

Excel 里对 `Fdescription` 按 Alt+Enter，不要嵌 Markdown 表或另开 Enums sheet——加载器当纯文本，Word 按 `\n` 拆段、顶端对齐。寄存器级说明放 `Fregdescription`，不要复制到每个字段。

## 一键生成（推荐）

1. 把 `.xlsx` 放进 `excel/` 目录  
2. **双击** `run_all.bat`  
3. 产物在 `out/<表名>/`（每个 Excel 一个子目录）：`*_apb_rf.v`、`*_ahb_rf.v`、`*_regs.h`、`*_rf.vh`、`*_ral_pkg.sv`、`*_regs.docx`

也可把含 Excel 的文件夹拖到 `run_all.bat` 上。

首次需已安装依赖（只需一次）：

```bash
cd rfgen
pip install -e .
```

## 命令行完整流程

```bash
python -m regtools validate path.xlsx --name myip
python -m regtools generate path.xlsx --out out --name myip --emit rtl,c-header,v-header,ral,docx
# → out/<xlsx文件名不含后缀>/...
```

或整目录（每个表各自子目录）：

```bash
python -m regtools generate excel --out out --emit rtl,c-header,v-header,ral,docx
# → out/foo/foo_apb_rf.v foo_ahb_rf.v ...
# → out/bar/bar_apb_rf.v bar_ahb_rf.v ...
```
