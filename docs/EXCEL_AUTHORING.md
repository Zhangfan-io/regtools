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
