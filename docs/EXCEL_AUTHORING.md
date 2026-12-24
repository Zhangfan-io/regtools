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

可选：`Fregtitle, Fregdescription, Ffunction, Fdescription, Open, Count, Stride`（`Count`/`Stride` 用于寄存器数组，见下文）

## AccessType 准则

**只填下列七名**（与 C/Verilog 注释、代码枚举完全一致；无别名、无 `Fstype`/`Fhtype`）：

`RF_RW` · `RF_WO` · `RF_W1C` · `RF_PULSE` · `RF_STICKY` · `EXT_STATUS` · `EXT_WT`

完整准则见 [`ACCESS_TYPES.md`](./ACCESS_TYPES.md)「命名准则」。

Word 手册「读写」列会映射成 `R/W` / `R/W*` / `R` / `W1C` / `W`（见同文档「显示映射」）；**Excel 里仍只填七名**，不要填手册短名。

## 地址

按 **hex 数字串** 解析。Excel 数字 `208` → `0x208`。建议用文本单元格。

## 总线选择（--bus）

- Excel 输入默认 `bus=apb`（影响 C 头/RAL 文件头标注等）；`--bus` 接受 `apb`、`ahb`、`axi4lite`（AXI4-Lite 别名 `axi4-lite`、`axi4lite`、`axil`、`axi-lite` 等，大小写不敏感并由 `BusType.parse` 规范化为 `axi4lite`）。
- `generate --emit rtl` **不传 `--bus`** 时仍同时生成 `<name>_apb_rf.v` 与 `<name>_ahb_rf.v`（默认输出不变）；传 `--bus axi4-lite` 时只生成 `<name>_axi4lite_rf.v`，`--bus apb` / `--bus ahb` 只生成对应一份。
- RAL package 固定包含 APB、AHB-Lite、AXI4-Lite 三套 bus item / adapter，与当前 `--bus` 选择无关。
- 多 block 工作簿的 `--bus` 对所有 block 生效（每个 block 各自输出到 `out/<workbook_stem>/<block_lower>/`）。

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

- `generate` 的 `--emit`、`--bus`、`--addr-width`、IP-XACT schema（`--ipxact-version 2014|2022`）与 VLNV 选项对所有 block 生效；每个 block 生成完整 IP-XACT component；`--name` 不适用于多 block（block 名来自 readme），会显式报错。
- IP-XACT 默认 VLNV name 为生成的 RTL 模块名 `<name>_<bus>_rf`（如 `sys_cfg_apb_rf`；`--bus axi4-lite` 时为 `sys_cfg_axi4lite_rf`），与 RTL 模块名一致，便于 autointeg 按 component name 匹配 RTL；`--ipxact-name` 仍可覆盖，memoryMap 的 addressBlock/register 名不变。
- 任一 block 或 readme 结构校验有错时，`validate` 汇总报错并 exit 1；`generate` / `check` 对该工作簿整体失败，不写出部分 block 产物。
- `validate` 逐 block 校验，并输出 block 数 / 寄存器数 / 字段数 / 错误警告数汇总；所有 block 的寄存器绝对地址、位域、关键字等仍走 `validate_report`，诊断带 `Sheet '<BLOCK>':` 前缀。
- `check --golden DIR` 对多 block 按 `DIR/<block_lower>/<filename>` 逐 block 对比（单表仍是 `DIR/<filename>`）。
- `normalize` 暂不支持多 block 工作簿，会显式报错。

## 寄存器数组（可选，Count / Stride / `{n}`）

单表 `regs` 工作表和每个多 block 的 block 工作表都支持两个可选列，用于**同布局寄存器数组**：

| 列名 | 默认 | 说明 |
|------|------|------|
| `Count` | 1 | 数组长度 N（正整数，十进制整数；0x 前缀也可解析） |
| `Stride` | 4 | 元素间字节步长；必须 `>= 4` 且为 4 的倍数（4 字节对齐） |

- 数组的 `RegsName` 必须含 `{n}` 占位符（如 `CH_CTRL{n}`、`cfg_info{n}`）。展开时把所有 `{n}` 替换为 `0..N-1`（十进制，大小写保持原样，例如 `CH_CTRL0`..`CH_CTRL3`）；展开后的名字是否合法/关键字/重名由现有 `validate_report` 检查。
- `{n}` 与 `Count` 的规则（明确约定）：
  - 含 `{n}` 时，**首行必须显式填写 `Count`**；`Count` 列缺失或单元格留空会报错（`Sheet '<sheet>' row N: register ... contains {n} but Count is missing; specify Count explicitly`）。
  - 含 `{n}` 且显式 `Count=1` 合法，按 N=1 展开为 `NAME0`（如 `CH_CTRL0`）。
  - 不含 `{n}` 时 `Count` 缺省/留空 = 1；若 `Count > 1` 则报错（`Count=N requires {n} placeholder`）。
- 同一数组的所有字段行保持 `RegsName` 相同且连续，字段照常按 MSB → LSB 排列；每行展开到全部元素，所以每个元素获得完全相同的字段/复位值/AccessType。
  - 同一数组的字段行共享 `Count`/`Stride`：首行显式填写后，后续同行字段行可留空继承；若再次显式填写则必须与首行一致，否则报 `Count mismatch` / `Stride mismatch`（带 sheet 与行号）。
- 地址公式：元素 `i`（0-based）的偏移 = `OffsetAddr + i * Stride`；整个数组占用区间 = `[OffsetAddr, OffsetAddr + (N-1)*Stride + 4)`（4 为 32 位寄存器字节宽）。
  - 单表工作簿没有 readme `RANGE`，数组越界/与其它寄存器或数组的绝对地址/解码地址冲突由现有 `validate_report` 报错，错误信息使用展开后的元素名（如 `CH_CTRL1`）。
  - 多 block 工作簿中整个数组区间必须落在所属 block 的 `[0, RANGE)` 内（`OffsetAddr + (N-1)*Stride + 4 <= RANGE`），否则报 `Sheet '<block>' row N: ... array span ... outside block RANGE ...`。
- `Fregtitle` / `Fregdescription` 如含 `{n}`，按元素索引替换（如 `Channel {n} Control` → `Channel 0 Control`）；不含则原样复用到每个元素（单寄存器若含 `{n}` 则索引为 0）。`Ffunction`/`Fdescription` 不做 `{n}` 替换。
- Count / Stride 非数字、`Count <= 0`、`Stride < 4` 或非 4 对齐，均报 `Sheet '<sheet>' row N: ...`（单表 sheet 名为 `regs` 或实际 sheet 名；多 block 为 block sheet 名）。
- 实现方式是**前端展开**：Excel 前端把数组展开成普通 `Register` 列表（无数组元数据），RTL / C 头 / RAL / SystemRDL / IP-XACT / Word 手册全部自动按普通寄存器处理；`dump-ir` 输出的也是展开后的普通 `registers`（不含 `Count`/`Stride`）。IR JSON 输入不要求支持数组语法。
- 示例：`examples/array_demo.xlsx`（`CH_CTRL{n}`，`Count=4`、`Stride=8`，偏移 `0x0/0x8/0x10/0x18`，含 `MODE`/`IRQ_CLR`/`EN` 三个字段；另有 `GLOBAL @ 0x40`）：

```bash
python -m regtools validate examples/array_demo.xlsx
python -m regtools generate examples/array_demo.xlsx --out out --emit rtl,c-header,v-header,ral,systemrdl,ipxact
# → out/array_demo/ 下包含 CH_CTRL0..CH_CTRL3 与 GLOBAL 的普通寄存器产物
```

- 限制：只支持**同布局**一维数组（所有元素字段/复位/AccessType 相同）；不支持每元素不同字段、嵌套/多维数组、后端原生数组/RAL 数组类型，也不支持 IR JSON 数组语法。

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
3. 产物在 `out/<表名>/`（每个 Excel 一个子目录）：`*_apb_rf.v`、`*_ahb_rf.v`、`*_regs.h`、`*_rf.vh`、`*_ral_pkg.sv`、`*_regs.docx`（AXI4-Lite RTL 不默认生成；命令行加 `--bus axi4-lite` 可只生成 `*_axi4lite_rf.v`）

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
