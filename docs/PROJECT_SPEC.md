# regtools / rfgen — 项目规格与交接文档

> **用途**：本文件是本项目的「完整理解」载体。新对话启动时优先阅读本文件；需求微调时优先改本文件，再改代码。  
> **工程根目录**：`rfgen/`（外层旧 RegMake / SVG / Word COM 已移除，不在本工程范围内）。  
> **版本语境**：可发布基线（Excel → IR → Verilog + C 头 + Verilog `.vh` + Word `.docx`）。  
> **UVM RAL 增量**：`--emit` 新增 `ral` 且已加入默认集合，生成自包含 `*_ral_pkg.sv`（UVM 1.2）；地址、access 映射与 adapter 约定见 `README.md` 的「输出文件」一节。  
> **SystemRDL / IP-XACT 增量**：`--emit` 新增 `systemrdl`（`<name>.rdl`）与 `ipxact`（`<name>.xml`），**不加入默认集合**；IP-XACT 现输出完整 1685-2014/1685-2022 component（memoryMaps + model/ports + parameters + fileSets），`--ipxact-version 2014|2022` 选择 schema（默认 2014），VLNV version 选项为 `--ipxact-vlnv-version`；VLNV name 默认等于生成的 RTL 模块名 `<name>_<bus>_rf`（如 `access_kinds_apb_rf` / `access_kinds_axi4lite_rf`，`--ipxact-name` 可覆盖），便于 autointeg 按 component name 匹配 RTL；地址语义、access 映射、端口/参数/文件集与校验方式见 `README.md` 的「输出文件」一节。  
> **cocotb 冒烟增量**：新增 `tests/cocotb/`（APB + AHB-Lite，共 8 个用例）与 CI `sim` job（Icarus Verilog + cocotb）；修正 AHB-Lite 字节/半字访问：`HADDR[1:0]` 用于选择字节通道，寄存器选择改用字对齐地址 `haddr & 12'hFFC`。  
> **多 block Excel 增量**：支持 `readme`（`BLOCK`/`OFFSET`/`RANGE`）+ 每 block 一个 regs 契约 sheet 的工作簿；示例 `examples/soc_multiblock.xlsx`；输出目录 `out/<workbook_stem>/<block_lower>/`，`dump-ir` 输出数组，`check --golden` 按 `DIR/<block_lower>/` 逐 block 对比；`normalize` 暂不支持多 block。完整格式见 `docs/EXCEL_AUTHORING.md`。  
> **寄存器数组增量**：单表与 block sheet 支持可选 `Count`/`Stride` + `RegsName` 中 `{n}` 占位符，由 Excel 前端展开为普通 `Register` `NAME0..NAME{N-1}`（偏移 `OffsetAddr + i*Stride`）；IR 与后端不改，所有后端自动生效；示例 `examples/array_demo.xlsx`；仅支持同布局一维数组。详见 `docs/EXCEL_AUTHORING.md`。  
> **AXI4-Lite 增量（1.2.0 第一轮，版本号暂保持 1.1.0）**：`BusType` 新增 `AXI4LITE`（值 `axi4lite`，`BusType.parse` 接受 `axi4-lite`/`axi4lite`/`axil`/`axi-lite` 等别名并规范化）；新增模板 `bus_axi4lite.j2` 与 `rf.v.j2` 分支生成 `<name>_axi4lite_rf.v`（保守单 outstanding 从机，AW/W 任意顺序独立握手锁存、写提交后下一周期 `bvalid`、读下一周期 `rvalid`，字对齐解码与 WSTRB 字节通道）；默认不传 `--bus` 仍只生成 APB + AHB-Lite，`--bus axi4-lite` 只生成 AXI4-Lite；RAL package 固定新增 `<name>_axi4lite_bus_item` / `<name>_axi4lite_adapter`；新增 `tests/cocotb/axi_tests.py`（6 个用例）与 `tests/test_axi4lite_backend.py`，CI `sim` job 生成三种总线并跑 14 个 cocotb 用例。详见 `README.md` 与 `tests/golden/access_kinds/access_kinds_axi4lite_rf.v`。
> **UVM 1.2 编译冒烟增量**：新增 `tests/uvm/ral_compile_tb.sv`（仅编译/elaborate harness，覆盖 `access_kinds_reg_block`、全部寄存器类与 APB/AHB-Lite/AXI4-Lite item/adapter）、`scripts/uvm_compile_smoke.sh` 与 CI `uvm-compile` job：下载固定 SHA256 的官方 Accellera UVM 1.2 tarball，生成 `access_kinds_ral_pkg.sv`，先试 Verilator 5.032（对未修改 UVM 1.2 失败），回退固定版本 slang v12.3 编译/elaborate 通过（`Build succeeded: 0 errors`，顶层 `ral_compile_tb`）。仅验证编译/elaboration，不运行 UVM 仿真，也不替代完整 UVM 验证回归。

---

# 第一部分：功能需求

## 1.1 产品目标

把 **Excel 寄存器表** 作为唯一人工权威源，自动生成：

1. **硬件**：APB / AHB-Lite 寄存器堆 Verilog（`*_apb_rf.v` / `*_ahb_rf.v`，默认一次两份）
2. **软件**：描述寄存器偏移与 bit 域的 C 头文件（`*_regs.h`）
3. **集成**：Verilog `` `define `` 头（`*_rf.vh`，`` `{name}_regfile_* `` 宏）
4. **文档**：Word 寄存器手册（`*_regs.docx`：一览表 + 位域缩略图 + 字段明细）

中间经过统一的 **IR（中间表示）** 与 **校验**，保证 RTL / C / VH / Word / 校验语义同源，避免多处脚本各自解释 Excel。

### 访问类型命名准则（硬性）

作者可见命名 **只有一套、七个字符串**，详见 [`ACCESS_TYPES.md`](./ACCESS_TYPES.md)：

| 准则 | 要求 |
|------|------|
| 唯一词汇表 | `RF_RW` / `RF_WO` / `RF_W1C` / `RF_PULSE` / `RF_STICKY` / `EXT_STATUS` / `EXT_WT` |
| 全局同名 | Excel `AccessType`、C 头注释、Verilog 注释、`AccessType`/`PortKind` 枚举 `.value` 必须相同（Word 手册「读写」列为显示映射，见 F5b） |
| 禁止兼容层 | Excel/解析不接受 `Fstype`×`Fhtype`；不接受 `RW`/`CONFIG`/`WT` 等短名别名 |
| 改类型先改文档 | 增删类型：先改本条款与 `ACCESS_TYPES.md`，再改 `models` / Excel / 后端 |

IR 的 `sw_access`/`hw_access` 仅为内部存盘，不是作者列名。

### 非目标（明确不做）

| 不做 | 说明 |
|------|------|
| SVG 位域图 | 旧 `svg-graphic-generation` 不迁移 |
| Word COM / EMF | 旧 `regdoc.py`（依赖本机 Word）不迁移；现用 `python-docx` 纯 Python 生成 |
| 旧 `RegMake_json.py` / `RegMake_verilog.py` 继续演进 | 仅历史参考，功能由本包替代 |
| SystemRDL / PeakRDL 绑定 | 可选远期；Excel 仍是作者 UI |
| AXI4-Lite burst / 多 outstanding / 完整 AXI4 | 当前 AXI4-Lite 已支持保守单 outstanding 寄存器访问（见 F4）；不做 burst、多 outstanding 或完整 AXI4 / AXI4 full |
| 完整 AHB burst | 不做；AHB 只支持 **AHB-Lite**（`htrans`/`hsize`；`hburst` 忽略；`hresp` 恒 OKAY） |
| 完整芯片级仿真套件 | 后续阶段；当前以单元测试 + 样例 / golden 为主 |

---

## 1.2 用户与使用场景

| 角色 | 需求 |
|------|------|
| 硬件工程师 | 改 Excel → 生成可对接逻辑的 `*_apb_rf.v` / `*_ahb_rf.v` |
| 软件工程师 | 同一 Excel → 得到 `*_regs.h`（OFFSET / Pos / Msk / Get / Set；W1C 为 `_Clr`） |
| 工具维护者 | 有 IR + 校验 + 测试，改生成器不怕语义漂移 |

### 典型工作流

```text
1. 编辑 examples/*.xlsx（或自有表，列契约见 1.4）
2. python -m regtools validate <xlsx> --name <mod>
3. python -m regtools generate <xlsx> --out out --name <mod>
   → out/<xlsx_stem>/<mod>_apb_rf.v
   → out/<xlsx_stem>/<mod>_ahb_rf.v
   → out/<xlsx_stem>/<mod>_regs.h
   → out/<xlsx_stem>/<mod>_rf.vh
   （加 --emit docx → 同目录 *_regs.docx；多表时每表独立子目录）
```

也可只生成一端，或从 IR JSON / 批量路径生成：

```bash
python -m regtools generate foo.xlsx --out out --name foo --emit rtl
python -m regtools generate foo.xlsx --out out --name foo --emit c-header
python -m regtools dump-ir foo.xlsx -o foo.ir.json --name foo
python -m regtools generate foo.ir.json --out out --addr-width 12
python -m regtools generate examples/*.xlsx --out out
python -m regtools check foo.xlsx --name foo --golden tests/golden/foo
python -m regtools validate foo.xlsx --format json
python -m regtools init-template -o examples/template_regs.xlsx
```

---

## 1.3 功能清单（已实现）

### F1 — Excel 读入

- 读取 `.xlsx`（`openpyxl`，`data_only=True`）
- **优先** sheet 名 `regs`，否则 active sheet
- 表头映射列名；跳过空行
- 一行 = 一个 **字段**；按 `RegsName` 聚合成寄存器
- 同名寄存器行必须 **连续**；Base/Offset 必须与首次一致
- 地址按 **十六进制数字串** 解析（见 1.5，与旧 RegMake 一致）
- Access 经 `parse_access_pair` 规范化进 IR
- **不在前端做完所有结构校验**；结构校验在 `validate`（生成器也会再跑）

### F2 — IR（中间表示）

- 类型化：`Module` → `Register[]` → `Field[]`
- 枚举：`BusType`、`SwAccess`、`HwAccess`、`AccessType`、`PortKind`
- Excel `AccessType` → IR `sw_access`/`hw_access`（JSON 存 `WR`/`W`/`R`/`W1C`/`W_PULSE`）
- 可 `to_dict` / `from_dict`（`dump-ir`）
- 派生：`abs_addr`、`decode_addr`、`signal_name`、access 布尔属性

### F3 — 校验

分级：

| 级别 | 行为 |
|------|------|
| **Error** | `validate` 失败；`generate` / `dump-ir` / 库生成 API 中止 |
| **Warning** | 打印到 stderr，不阻断 |

**Error（必须拦住）**

- 模块/寄存器/字段空名或非法标识符 `[A-Za-z_][A-Za-z0-9_]*`
- **Verilog 关键字**作模块/寄存器/字段名（或派生信号恰好为关键字）
- 无寄存器 / 寄存器无字段
- 位宽 ≠ msb−lsb+1；位越界（相对 `data_width`）
- 寄存器内位重叠
- **绝对地址**冲突（不同 `RegsName` 同 `base+offset`）
- **解码地址**冲突（`abs & ((1<<addr_width)-1)` 相同）
- 不支持的 access 对
- 复位值非 hex 或装不进字段位宽
- 字段未按 **MSB→LSB** 排列（RTL 读 mux 依赖顺序）
- 同寄存器字段名重复（大小写不敏感）
- 寄存器名重复
- 全局 RTL 信号名冲突（`{reg}_{field}`、`*_sel`、`*_wrdata`）
- `data_width != 32`（当前后端写死 32 位字）

**Warning**

- 地址未按字对齐（`data_width/8`）
- 名称是 C 关键字
- **多个 BaseAddr**（允许；C 头：`BASE_N_ADDR` + 绝对 `ADDR` + 相对该 Base 的 `OFFSET`）
- Excel **数字格**地址且 hex/十进制解释不一致（如 `208`→`0x208`；`0`/`4` 不告警）

### F4 — Verilog 生成（APB / AHB-Lite / AXI4-Lite）

- 模块名：`{module.name.lower()}_{bus}_rf`（`bus` 为 `apb` / `ahb` / `axi4lite`）
- 参数：`DW = data_width-1`，`AW = addr_width-1`（默认 31 / 11 → 端口 `[31:0]` / `[11:0]`）
- 按 access 矩阵生成 logic 端口、sel、写逻辑、写透传、读 OR-mux
- 字节通道写：移植旧 `bit8_align`（`reg_wr[3:0]`）
- AHB-Lite / APB / AXI4-Lite 共用字段逻辑（`reg_core.j2`）；总线壳在 Jinja 模板 `rf.v.j2` + `bus_apb.j2` / `bus_ahb.j2` / `bus_axi4lite.j2`
- **AHB-Lite 契约**：
  - 有效传输：`hsel && hreadyin && htrans[1]`（NONSEQ/SEQ）；IDLE/BUSY 不启事务
  - 字节使能：由 **`hsize` + `haddr`** 在地址相位算出，打拍到数据相位写 `hwdata`
  - **`hburst` 忽略**（端口保留便于接标准 AHB-Lite 互联）
  - **`hresp` 恒 OKAY**；不做 ERROR；APB **`pslverr` 恒 0**
  - `hreadyout` 恒 1（无等待）
- **AXI4-Lite 契约**：
  - 端口：`aclk`、`aresetn`（异步低有效复位）；AW `awaddr[AW:0]`/`awvalid`/`awready`；W `wdata[DW:0]`/`wstrb[3:0]`/`wvalid`/`wready`；B `bresp[1:0]`/`bvalid`/`bready`；AR `araddr[AW:0]`/`arvalid`/`arready`；R `rdata[31:0]`/`rresp[1:0]`/`rvalid`/`rready`；随后是既有 logic 端口
  - 保守单 outstanding：AW 与 W 可任意先后或同时到达并各自握手锁存（已锁存一侧 ready=0）；两者齐备的周期提交一次写（`wstrb` 经 `reg_wr[3:0]` 字节通道），下一周期拉高 `bvalid`、`bresp=OKAY` 并保持到 `bready`；`bvalid=1` 期间 `awready`/`wready=0`
  - 读：空闲时 `arready=1`；接受 AR 后锁存字对齐地址，下一周期拉高 `rvalid` 并输出 `rdata`/`rresp=OKAY`，保持到 `rready`；`rvalid=1` 期间 `arready=0`
  - 字对齐解码：`awaddr`/`araddr` 均 `& addr_word_mask`（屏蔽 `[1:0]`）；保留地址读 0、写忽略
  - 读写独立命中：`<reg>_sel_wr`（`reg_cs && reg_addr==lit`）与 `<reg>_sel_rd`（`reg_rd && reg_rd_addr==lit`）分离，`<reg>_sel = wr | rd`；存储/`*_wen` 仅用 `_sel_wr`，读 mux 仅用 `_sel_rd`，同周期读写不同寄存器不串扰
  - `EXT_WT`：`*_sel` 读地址命中与写提交周期有效；`*_wen = wr_hit && |reg_wr`，`*_wrdata` 仅在写提交周期有效；`bresp`/`rresp` 恒 OKAY
  - `--bus axi4-lite`（别名 `axi4lite`/`axil`）只生成 `<name>_axi4lite_rf.v`；不传 `--bus` 时默认仍只输出 APB + AHB-Lite 两份（默认 golden/输出不变）
- **相对旧生成器的有意修正**（见 2.9）

### F4b — Verilog 头文件（`` `define `` 宏，include 一次后直接展开）

- 只生成 **`{name}_rf.vh` 一个文件**；内容是多行 `` `define {name}_regfile_* `` 宏（带 include guard）
- **编译用法**：在需要展开这些宏的每个 `.v` **文件顶部** `` `include "{name}_rf.vh" `` **一次**（把宏定义载入编译单元）；使用处直接写 `` `{name}_regfile_declare `` / `` `{name}_regfile_input `` 等，**不要**再包一层 define/include/undef
- **策略：全量分发（full fanout）** — 叶子声明完整 logic 端口集；未用 input 交综合优化。Excel/IR 变更后 `generate`，保留 include + 宏调用即可
- 端口列表与 `*_rf.v` 同源（`build_logic_ports`）
- 宏（`{n}` = module 名小写；完整名如 `` `rcc_regfile_declare ``）：
  - `` `{n}_regfile_declare `` — 全部 logic `wire`（顶层一次）
  - `` `{n}_regfile_input `` / `` `_output `` / `` `_ports `` — 叶子端口（前置逗号；`ports` = 双向）
  - `` `{n}_regfile_connect `` — 全部 `.sig(sig)`（RF 例化或完整叶子）
  - `` `{n}_regfile_connect_input `` / `` `_connect_output `` — 匹配只声明了 input/output 的叶子例化
  - `` `{n}_regfile_tieoff `` — RF input 拉 0（bring-up）
- CLI：`--emit v-header`（默认已包含）

### F5 — C 头文件生成

- 文件名：`{module.name.lower()}_regs.h`
- 宏：include guard、`volatile uint32_t` 指针
- **单 BaseAddr**：`BASE_ADDR` + `OFFSET` + `ADDR = BASE+OFFSET`
- **多 BaseAddr**：`BASE_N_ADDR`（按首次出现顺序）+ 按 Base 分段注释；每寄存器绝对 `ADDR` 与相对该 Base 的 `OFFSET`
- 每字段：`Pos` / `Msk` / `Get`；RW/WO/PULSE/WT 另有 `Set`；**W1C / STICKY 仅 `Clr(val)`**（写 1 清，无 Set）
- 注释含位范围、**`AccessType` 七名**、reset、功能摘要

### F5b — Word 寄存器手册（`.docx`）

- 文件名：`{module.name.lower()}_regs.docx`
- 依赖：`python-docx`（无 Word COM；旧 `regdoc.py` 不迁移）
- 内容：
  1. **寄存器一览**：偏移 / 名称 / 复位字 / 说明
  2. 每寄存器：**位域缩略图** — **一张** 4×16 表（行：31–16 位号 → 域名 → 15–0 位号 → 域名；多比特横向合并；空位 `Res.`；固定列宽）
  3. 每寄存器：**位域说明**表（位域 / 标记 / 功能 / 说明 / **读写**）；空位 `Reserved`，读写为 `R`
- **说明列 = Excel `Fdescription`**：IR 保留换行；Word 按 `\n` 分段、数据行顶端对齐、说明列加宽。不回写 Excel、不改作者原文。功能列 = `Ffunction`（空则 `Fname`）。见 [`EXCEL_AUTHORING.md`](./EXCEL_AUTHORING.md)
- **读写列 = 手册显示映射**（`regtools.handbook`），**不是** Excel/`AccessType` 别名；完整表与「为何不缩成五种」见 [`ACCESS_TYPES.md`](./ACCESS_TYPES.md)
  | AccessType | 手册读写 |
  |------------|----------|
  | `RF_RW` | `R/W` |
  | `EXT_WT` | `R/W*`（写透传） |
  | `EXT_STATUS` | `R` |
  | `RF_W1C` / `RF_STICKY` | `W1C` |
  | `RF_WO` / `RF_PULSE` | `W` |
- 文首注明 `R/W*` 与 `RF_STICKY` 同周期硬件置位优先
- 位占用 / reserved 与 RTL 共用 `regtools.bits`
- CLI：`--emit docx`（**不**在默认 emit 中）
- `check` 对 `.docx` 只校验存在且非空（不做二进制全文 diff）
- 样例 IR：`examples/gtzc_seccfgr.ir.json`

### F6 — CLI

| 命令 | 作用 |
|------|------|
| `validate` | 解析 + 校验；`--format text\|json` |
| `dump-ir` | 写出规范化 IR JSON |
| `generate` | 默认 `--emit rtl,c-header,v-header`；可加 `docx`；输入可为 Excel、IR JSON、目录或 glob |
| `check` | 重生成并与 `--golden` 目录全文 diff（`.docx` 仅存在性） |
| `init-template` | 写出带列契约与 README sheet 的起步 Excel |
| `normalize` | 统一 Excel 显示；`RegsName` / `Fname` / `Fregtitle` 强制大写 |

公共参数：`inputs`、`--bus apb\|ahb`、`--name`（单输入）、`--addr-width`  
入口：`regtools` / `python -m regtools` / `python -m regtools.cli`

### F7 — 工程样例与测试

- 官方样例：`examples/access_kinds.ir.json`（七种：`RF_RW`/`RF_WO`/`EXT_STATUS`/`RF_W1C`/`RF_PULSE`/`RF_STICKY`/`EXT_WT`）
- Word 样例：`examples/gtzc_seccfgr.ir.json`（安全配置位图手册）
- 起步模板：`python -m regtools init-template`（写出带列契约的 Excel）
- pytest：models/validate、excel、rtl、c_header、bits、docx、cli/golden；可选 Verilator/iverilog lint（无工具则 skip）
- Golden：`tests/golden/access_kinds/`（另保留可选遗留 IP 快照目录）
- CI：`.github/workflows/ci.yml`（pytest + access_kinds generate/check + init-template 烟测）
- 生成器路径必须经校验（无效 IR 不能静默出码）

---

## 1.4 Excel 列契约（作者需求）

| 列名 | 必填 | 含义 | 备注 |
|------|------|------|------|
| RegsName | 是 | 寄存器标识 | 分组键；同名行须连续 |
| BaseAddr | 是 | 基址 | hex 数字串语义 |
| OffsetAddr | 是 | 偏移 | hex 数字串语义 |
| Fname | 是 | 字段名 | |
| Fstart | 是 | MSB | ≥ Fend |
| Fend | 是 | LSB | |
| Fwidth | 是 | 位宽 | = Fstart−Fend+1 |
| AccessType | 是 | 访问类型 | 仅七名：`RF_RW` / `RF_WO` / `RF_W1C` / `RF_PULSE` / `RF_STICKY` / `EXT_STATUS` / `EXT_WT` |
| Freset | 是 | 复位 | hex，可带 `0x` |
| Fregtitle | 否 | 寄存器标题 | 仅首行有意义；进 IR/C 注释 |
| Fregdescription | 否 | 寄存器说明 | 同上 |
| Ffunction | 否 | 字段功能短述 | 进 IR/C 注释 |
| Fdescription | 否 | 字段详述 | 进 IR |
| Open | 否 | 字段开关 | **若列存在**：仅 `Open=1` 的行进入生成；`0`/空跳过。列不存在则全部收录 |

### 行模型

- 一行一个字段，不是一行一个寄存器。
- 字段在表中顺序 = 生成顺序，且必须 **MSB → LSB**（高位字段在上）。

---

## 1.5 地址解析需求（易踩坑，必须遵守）

与旧 RegMake 一致：

1. 单元格先变成字符串；
2. 再按 **十六进制** 解析；
3. Excel **数值** `208` → 字符串 `"208"` → `0x208`（**不是**十进制 208）。

因此：

- 文本 `"D0"` → `0xD0`
- 数字 `208` → `0x208`
- 若误把「十进制 208」写成数字格，会被当成 `0x208`。

绝对地址：`abs = BaseAddr + OffsetAddr`（已按上式解析后的整数相加）。

---

## 1.6 Access 功能矩阵

见 [`ACCESS_TYPES.md`](./ACCESS_TYPES.md)。Excel / 注释 / 枚举同一套七名。代码来源：`models._ACCESS_TYPE_TABLE`。

| AccessType | IR `(sw, hw)` | PortKind | RTL 行为 | C 头 |
|------------|---------------|----------|----------|------|
| `RF_RW` | WR, R | RF_RW | `output reg`；写；读回 | Get/Set |
| `RF_WO` | W, R | RF_WO | `output reg`；读 mux→0 | Get/Set |
| `EXT_STATUS` | R, WR | EXT_STATUS | `input`；只读 | Get |
| `EXT_WT` | WR, WR | EXT_WT | `*_sel`/`*_wen`/`*_wrdata` | Get/Set |
| `RF_W1C` | W1C, R | RF_W1C | 写 1 清 | Get/**Clr** |
| `RF_PULSE` | W_PULSE, R | RF_PULSE | 一拍脉冲；读→0 | Get/Set |
| `RF_STICKY` | W1C, WR | RF_STICKY | HW `*_set` + SW W1C | Get/**Clr** |

其它值：**拒绝**。`EXT_WT` 下游必须用 `*_wen`，不要单靠 `*_sel`。
---

## 1.7 输出物需求

### Verilog（`{name}_apb_rf.v` / `{name}_ahb_rf.v` / `{name}_axi4lite_rf.v`）

- 默认 **一次写出 APB 与 AHB-Lite 两份**；`--bus apb|ahb` 只出对应一种；`--bus axi4lite`（别名 `axi4-lite`/`axil` 等）只出 AXI4-Lite 一份。模块名带总线：`{name}_apb_rf` / `{name}_ahb_rf` / `{name}_axi4lite_rf`
- 缩进 **4 空格**；端口 `dir` / `wire|reg` / 位宽 / 名字列对齐
- APB：`pclk/prstn/paddr/psel/penable/pwrite/pwdata/pstrb/pready/pslverr/prdata` + logic
  （`reg_wr` / `reg_cs` / `reg_addr` / `reg_rd` 为模块内部线，非端口）
- AHB-Lite：`hclk/hrstn/hsel/haddr/hsize/htrans/.../hrdata` + logic（见 F4）
- AXI4-Lite：`aclk/aresetn` + AW/W/B/AR/R 通道端口 + logic（见 F4）；`reg_wr`/`reg_cs`/`reg_addr`/`reg_rd`/`reg_rd_addr` 等为内部线，非端口
- 每寄存器（APB/AHB）：`assign {reg}_sel = reg_cs && (reg_addr == <decode_lit>)`；AXI4-Lite 另有 `_sel_wr`/`_sel_rd`，组合 `_sel = _sel_wr | _sel_rd`
- 读数据：各寄存器项 OR 复用；字段拼接含间隙补 0；**必须包含最后一个字段**（旧 AHB bug 已修）

### C（`{name}_regs.h`）

见 F5。命名一律大写标识符清洗（非 `[A-Za-z0-9_]` → `_`）。

- 单基：`BASE_ADDR` + `OFFSET` / `ADDR`
- 多基：`BASE_N_ADDR` + 按 Base 分组的绝对 `ADDR`

---

## 1.8 验收标准（功能层面）

1. `examples` 三张表 + `access_kinds.ir.json`：`validate` 无 error（sysreg 允许多 Base **warning**）。
2. 默认 `generate`（rtl + c-header + v-header）对样例成功写出三类文件。
3. `pytest` 全绿；`check --golden` 对 `rcc` / `sysreg` / `sramc` / `access_kinds` 通过。
4. 无效 IR 直接调 `generate_verilog` / `generate_c_header` / `generate_verilog_header` 抛 `ValidationError`。
5. 故意制造：位重叠、解码别名、非 MSB→LSB、非法 access → 必须失败。

---

# 第二部分：架构与细节

## 2.1 背景与重构动机（对话共识）

**旧状态**：Excel → 松耦合脚本链（JSON 扁平行 → Verilog 字符串拼接；另有 Node SVG、Word COM）。问题包括：无真正 IR、AHB/APB 复制、语义多处解释、交互/CLI 混杂、文档与 RTL 不同步、难以长期维护。

**重构决策**：

- 做成长期维护的 **Register Compiler**，不是继续堆脚本。
- **只做** Excel → IR → Verilog + C 头 + `.vh` + Word 手册（`python-docx`）；**不做** SVG / Word COM。
- 新代码与样例集中在子目录 **`rfgen/`**；外层旧资产已删除。
- 正确性优先于厚文档/全量仿真；本规格文档用于交接与微调。

### 2.1.1 Word 手册与 AccessType（后续对话结论）

| 结论 | 说明 |
|------|------|
| Word 是正式后端 | Excel/IR → `*_regs.docx`；`--emit docx`；位图 **一张** 4×16 表 |
| 作者词表仍为七种 | **不**把 AccessType 缩成五种；合并会丢 RTL/端口语义（见 `ACCESS_TYPES.md`） |
| 手册用显示映射 | 「读写」列：`R/W` / `R/W*` / `R` / `W1C` / `W`；实现 `regtools.handbook` |
| `EXT_WT` → `R/W*` | 贴近常见手册写法，用 `*` 标写透传，不用单独 `WT` 标签 |
| `RF_STICKY` 硬件优先 | `q <= (q & ~clr) \| set`；同周期 set 赢 |
| C 头仍印七名 | 对接生成物的人看 AccessType；手册读者看读写标签 |

细则与映射表：[`ACCESS_TYPES.md`](./ACCESS_TYPES.md)。功能条目：§F5b。

---

## 2.2 目录与包结构

```text
rfgen/                          ← 工程根（可独立打开为 workspace）
  pyproject.toml                ← 包名 regtools，入口 regtools
  README.md                     ← 短用法
  .gitignore
  .github/workflows/ci.yml      ← pytest + generate + golden check
  .cursor/rules/                ← Cursor 规则（架构 / Excel / RTL）
  docs/
    PROJECT_SPEC.md             ← 本文件（完整交接）
    ACCESS_TYPES.md             ← AccessType / PortKind 矩阵与例子
    EXCEL_AUTHORING.md          ← 作者踩坑点（地址 hex 等）
  examples/                     ← Excel + access_kinds.ir.json + template
  out/                          ← 生成物（gitignore）
  tests/
    golden/                     ← rcc / sysreg / sramc / access_kinds
  src/regtools/
    __init__.py                 ← 导出公开 IR/校验/load API
    __main__.py                 ← python -m regtools
    cli.py
    load.py                     ← Excel / IR JSON 统一加载 + 路径展开
    models.py                   ← IR + access 矩阵
    validate.py
    frontend/excel.py
    backends/
      c_header.py
      rtl/
        emitter.py
        verilog_header.py       ← *_rf.vh（`{name}_regfile_*` 宏）
        templates/
          rf.v.j2               ← 入口；include 下列 partials
          ports.j2 / bus_apb.j2 / bus_ahb.j2 / reg_core.j2
```

依赖：`openpyxl`、`Jinja2`；开发：`pytest`。Python ≥ 3.10。

---

## 2.3 数据流

```text
                    ┌──────────────────┐
  *.xlsx ──────────►│ frontend.excel   │
                    │ load_excel()     │
                    └────────┬─────────┘
  *.json ── load_module ─────┤
                             │ Module IR (+ optional source_row)
                             ▼
                    ┌──────────────────┐
                    │ validate_report  │◄── CLI 先跑；生成器再 ensure_valid
                    └────────┬─────────┘
                             │
         ┌───────────┬───────┼────────────────┬─────────────────────┐
         ▼           ▼       ▼                ▼                     ▼
    dump-ir JSON  check  generate_verilog  generate_c_header  generate_verilog_header
                             │                │                     │
                             ▼                ▼                     ▼
                          *_apb_rf.v / *_ahb_rf.v   *_regs.h              *_rf.vh
```

**硬约束**：库路径生成也必须 `ensure_valid`，禁止「手搓脏 IR 直接出码」。

---

## 2.4 IR 模型细节

### BusType

- `APB` / `AHB` / `AXI4LITE`（值 `apb` / `ahb` / `axi4lite`；AHB 生成 **AHB-Lite** 从设备，AXI4LITE 生成 **AXI4-Lite** 从设备）
- `BusType.parse(...)` 统一解析（CLI 与 excel 共用语义）：大小写不敏感、`_` 归一为 `-`；AXI4-Lite 别名 `axi4-lite`、`axi4lite`、`axil`、`axilite`、`axi-lite` 均规范化为 `BusType.AXI4LITE`；`ahb-lite` 规范化为 `AHB`

### SwAccess / HwAccess

IR 存盘字段（非 Excel 作者列）：

- SW：`R` | `W` | `WR` | `W1C` | `W_PULSE`
- HW：`R` | `WR`
- 仅接受上述枚举值（无 Excel 风格别名）

### AccessType / PortKind

七名完全一致：`RF_RW` `RF_WO` `RF_W1C` `RF_PULSE` `RF_STICKY` `EXT_STATUS` `EXT_WT`

→ **[`ACCESS_TYPES.md`](./ACCESS_TYPES.md)**

| AccessType | PortKind | 值在哪 |
|------------|----------|--------|
| `RF_RW` | `RF_RW` | RF |
| `RF_WO` | `RF_WO` | RF |
| `RF_W1C` | `RF_W1C` | RF |
| `RF_PULSE` | `RF_PULSE` | RF |
| `RF_STICKY` | `RF_STICKY` | RF（外部 `*_set`） |
| `EXT_STATUS` | `EXT_STATUS` | 外部（RF 只读） |
| `EXT_WT` | `EXT_WT` | 外部（RF：读 + 写选通/数据） |

### Field

| 字段 | 含义 |
|------|------|
| name, msb, lsb, width | 位域 |
| sw_access, hw_access | IR 枚举（由 `AccessType` 映射） |
| reset | hex 字符串（通常无 `0x` 前缀） |
| function, description | 可选文档 |
| source_row | 可选；Excel 1-based 行号，供校验诊断 |

属性：`access_type`、`port_kind`、`is_rf_storage_write`、`is_rf_rw` / `is_rf_wo` / `is_rf_w1c` / `is_rf_pulse` / `is_rf_sticky`、`is_ext_status`、`is_ext_wt`、`reads_as_zero`  
方法：`signal_name(reg_name)` → `f"{reg}_{field}".lower()`

### Register

| 字段 | 含义 |
|------|------|
| name, base_addr, offset | 寻址整数 |
| title, description | 可选 |
| fields | 有序列表 |

- `abs_addr = base_addr + offset`
- `decode_addr(addr_width) = abs_addr & ((1<<addr_width)-1)`
- `signal_prefix = name.lower()`
- `has_ext_wt`

### Module

| 字段 | 默认 | 含义 |
|------|------|------|
| name | | 模块名（影响文件名与宏前缀） |
| bus | | APB / AHB（后者生成 AHB-Lite） |
| registers | | |
| data_width | 32 | **必须为 32** |
| addr_width | 12 | 解码位宽 |

### Access 矩阵唯一来源

```text
models.AccessType / PortKind / _ACCESS_TYPE_TABLE
models.SUPPORTED_ACCESS_PAIRS
models.parse_access_pair
models.access_type_for / port_kind_for
```

`validate` **导入同一集合**，禁止再维护第二份矩阵。完整作者说明见 [`ACCESS_TYPES.md`](./ACCESS_TYPES.md)。

---

## 2.5 Excel 前端细节（`frontend/excel.py`）

1. `REQUIRED_COLUMNS` 缺失 → 立即 `ValueError`
2. `parse_addr`：bool 拒绝；int/float 先 `str` 再 `int(s,16)`；字符串优先 hex，失败再 `int(s,0)`
3. `_coerce_int`：位域用十进制（或 `0x`）
4. `_coerce_reset`：去 `0x` 前缀存 IR
5. 聚合：`reg_index`；再次出现同名但中间插入了别的寄存器 → 报「必须 contiguous」
6. 同名再次出现时检查 Base/Offset 一致；title/description 仅在空时补首个非空
7. `module.name = module_name or excel_path.stem`（故 `rcc_full.xlsx` 默认模块名 `rcc_full`，发布时常加 `--name rcc`）

---

## 2.6 校验细节（`validate.py`）

- `ValidationReport(errors, warnings)` / `ValidationError`
- API：`validate_report`（完整）、`validate_module`（仅 errors 列表）、`ensure_valid`（失败抛错并返回 module）
- 已去掉冗余的 `assert_valid` 分叉

解码冲突示例：同一 `base`，`offset=0x000` 与 `offset=0x1000`，在 `addr_width=12` 时 decode 均为 `0x000` → **error**（RTL sel 会别名）。

---

## 2.7 RTL 后端细节（`backends/rtl`）

### emitter.py 职责

| 函数 | 作用 |
|------|------|
| `build_logic_ports` | 端口列表；`EXT_WT` 的 `*_sel`/`*_wen` 各最多一次；`RF_STICKY` 的 `*_set`；AXI4-Lite sel 注释 |
| `build_selects` | 所有寄存器的 sel（及 wen）assign 信息；AXI4-Lite 附带 `wr_hit`/`rd_hit` 内部线名 |
| `bit8_align_lanes` | 按字节 lane 切写使能 |
| `build_storage_blocks` | 按寄存器合并的 always 块（store / W1C / pulse）；AXI4-Lite 用 `_sel_wr` 门控 |
| `build_sticky_fields` | `RF_STICKY`：`(q & ~clr) \| set`（同周期 **HW set 优先**）；AXI4-Lite 用 `_sel_wr` |
| `build_write_throughs` | `EXT_WT`：门控 `*_wrdata`（仅 `wen` 时有效） |
| `build_read_concat` | 单寄存器 32 位拼接（MSB 起，WO/pulse→`'b0`，补洞） |
| `build_read_mux` | 读 OR-mux；>8 项时分组；AXI4-Lite 用 `_sel_rd` |
| `generate_verilog` | `ensure_valid` + 渲染模板；APB `pslverr` 恒 0；AXI4-Lite 写数据/读地址走内部 `reg_wdata`/`reg_rd_addr` |

### 模板

- `rf.v.j2` 组装：`ports.j2` +（`bus_apb.j2` / `bus_ahb.j2` / `bus_axi4lite.j2`）+ `reg_core.j2`
- APB：`reg_wr` 为内部线；`*_wen = sel && |reg_wr`；`pslverr` 恒 0
- AHB-Lite：`htrans[1]` 启事务；字节使能来自 `hsize`/`haddr`；`hburst` 忽略；`hresp` 恒 OKAY
- AXI4-Lite：`aw_hs`/`w_hs` 独立握手 + `aw_pending`/`w_pending` 锁存；`wr_commit = aresetn && !bvalid_r && (aw_pending||aw_hs) && (w_pending||w_hs)`；`reg_cs=wr_commit`、`reg_wr={4{wr_commit}}&w_strb_sel`、`reg_wdata=w_data_sel`；读 `rvalid_r` + `ar_addr_q` 驱动 `reg_rd`/`reg_rd_addr`；`bresp`/`rresp` 恒 OKAY
- `reg_core.j2`：普通总线 `sel = reg_cs && (reg_addr==lit)`；AXI4-Lite 生成 `_sel_wr`/`_sel_rd` 并令 `_sel = _sel_wr | _sel_rd`，`*_wen = _sel_wr && |reg_wr`
- `EXT_WT`：下游必须用 `*_wen`，不要单靠 `*_sel`（APB SETUP 可先拉高 sel；AXI4-Lite 写提交周期拉高 `_sel_wr`/`wen`）

### 命名约定

- 字段信号：`{regs}_{field}`.lower()
- 选通：`{regs}_sel`.lower()；`EXT_WT` 另有 `{regs}_wen`
- `EXT_WT` 数据：`{signal}_wrdata`（门控）
- Sticky：`{signal}_set`（HW 置位输入）

### `bit8_align_lanes`

按字节 lane 与字段 `[msb:lsb]` **求交** 生成 `reg_wr[i]` 写切片（行为与旧分支逻辑等价，实现更清晰）。

### 有意不同于旧 RegMake 之处

1. AHB 读 mux **包含最后一字段**
2. `*_wrdata` 命名统一
3. `EXT_WT` 字段不再重复声明多个 `*_sel` 端口
4. 校验失败则不生成
5. 工程化包结构 / Jinja / CLI

### 设计取舍

1. 地址 hex 字符串解析
2. 12 位解码掩码默认
3. APB/AHB 端口与字节写切分
4. Access 仅七名 `AccessType`（无旧短名 / 无 Fstype×Fhtype）

---

## 2.8 C 头后端细节（`backends/c_header.py`）

- `c_ident`：大写 + 非法字符变 `_`
- 单基：`{P}_BASE_ADDR`，`{P}_{REG}_OFFSET`，`{P}_{REG}_ADDR`，`{P}_{REG}` 指针宏
- 多基：`{P}_BASE_{N}_ADDR`；按 BaseAddr 首次出现顺序分段；每寄存器 `OFFSET`（相对该 Base）+ 绝对 `ADDR`
- 位宏：`{P}_{REG}_{FIELD}_Pos/_Msk/_Get`；可写字段 `_Set`；W1C/STICKY 为 `_Clr(val)`（无 `_Set`）
- 字段注释中的访问类型用 **`AccessType` 七名**（`RF_RW`/`RF_WO`/`RF_W1C`/`RF_PULSE`/`RF_STICKY`/`EXT_STATUS`/`EXT_WT`）
- `generate_c_header` 内 `ensure_valid`

软件使用示例：

```c
#include "rcc_regs.h"
uint32_t v = RCC_CR;
if (RCC_CR_PLLRDY_Get(v)) { ... }
RCC_CR = RCC_CR_PLLON_Set(RCC_CR, 1);
```

---

## 2.9 CLI 细节（`cli.py`）

- 统一经 `load.load_module` / `expand_inputs`（Excel、IR JSON、目录、glob）
- 先 `validate_report`；打印 warnings；errors 时 generate/dump/check 退出码 1
- `--emit` 允许 `rtl`、`c-header`、`v-header`、`ral`、`systemrdl`、`ipxact`、`docx`（逗号组合）；默认 `rtl,c-header,v-header,ral`
- `--bus`：Excel 默认 apb；IR JSON 保留文件内 bus，除非显式传入。`generate --emit rtl` **省略 `--bus` 时同时写出 APB 与 AHB-Lite 两份（默认不变）**；指定 `apb`/`ahb`/`axi4lite`（别名 `axi4-lite`/`axil` 等）则只出一种
- `--name` 覆盖模块名（**仅单输入**；正式 IP 强烈建议使用短名）
- 批量 `generate` / `check`：若多个输入写出同名 `{mod}_apb_rf.v` 等 → **失败**（防静默覆盖）
- `--addr-width` 覆盖 IR 解码位宽
- `validate --format json`：机器可读结果
- `check --golden DIR`：与已提交生成物全文对比
- `init-template`：起步 Excel（`regs` + `README` sheet）
- `normalize`：统一 Excel 显示样式（列宽/行高/字体）；不改单元格内容

---

## 2.10 寻址与总线宽度（易误解点）

| 概念 | 值 | 说明 |
|------|-----|------|
| IR `addr_width` | 默认 12 | 掩码位数 |
| Verilog `AW` | `addr_width - 1` → 11 | 端口 `[AW:0]` 共 12 根线 |
| 解码公式 | `abs & ((1<<addr_width)-1)` | **不是** `((1<<AW)-1)` 若把 AW 当成 12 |
| IR `data_width` | 必须 32 | 读 mux / 模板 rdata 按 32 位 |
| Verilog `DW` | 31 | 数据端口 `[DW:0]` |

---

## 2.11 样例 IP

| 样例 | 特点 |
|------|------|
| `access_kinds.ir.json` | **官方样例**；覆盖七种：`RF_RW`/`RF_WO`/`EXT_STATUS`/`RF_W1C`/`RF_PULSE`/`RF_STICKY`/`EXT_WT` |
| `init-template` | 带列契约的起步 Excel（按需生成，不强制入库） |
| `tests/golden/{rcc,sysreg,sramc}/` | 可选遗留 IP 快照（无对应 Excel 时本地/CI 不依赖） |

---

## 2.12 测试策略（当前）

- `tests/test_models_validate.py`：access、重叠、碰撞、复位、顺序、data_width、roundtrip、行号诊断
- `tests/test_excel_frontend.py`：最小 xlsx、地址 hex 数字约定、可选 rcc 烟测
- `tests/test_normalize.py`：Excel 显示归一化（不改单元格值）
- `tests/test_rtl_emitter.py`：APB/AHB-Lite 结构、写透传 sel 一次、无效 IR 拒绝、byte lane 求交、AHB-Lite 标注 / `hresp` 恒 OKAY / APB `pslverr` 恒 0
- `tests/test_axi4lite_backend.py`：BusType/CLI 别名与默认输出不变、AXI4-Lite golden / 端口 / 结构 / 字节通道、直接 Module(bus=AXI4LITE) 生成与 C 头分支、RAL 固定三套 adapter + golden、`check --bus axi4-lite`
- `tests/test_ral_backend.py`：RAL 结构/地址/字段映射/adapter（含 AXI4-Lite 共 12 个类）
- `tests/cocotb/`：`apb_tests.py`（5）、`ahb_tests.py`（3）、`axi_tests.py`（6）与 `run_smoke.py`（生成 APB+AHB+AXI4-Lite 并串联运行）
- `tests/test_c_header.py`：宏形态、多 Base 分组、rcc 烟测
- `tests/test_verilog_header.py`：`*_regfile_*` 宏、与 RTL 端口一致、无效 IR 拒绝
- `tests/test_cli_golden.py`：IR 加载、`--format json`、`generate` from JSON、`check` golden、`init-template`、可选 lint
- Golden 目录：`tests/golden/access_kinds/`（另可有遗留 IP 快照）

**可选 / 未强制**：本机无 Verilator/iverilog 时 lint 用例 skip；完整 cocotb 仿真仍非门槛。

---

## 2.13 Cursor / 协作约定

- `.cursor/rules/regtools-architecture.mdc`：总范围与流水线  
- `.cursor/rules/excel-ir-contract.mdc`：Excel 契约  
- `.cursor/rules/rtl-backend.mdc`：RTL 命名与模板  

新对话建议开场：「阅读 `docs/PROJECT_SPEC.md`，按其中需求与架构继续。」

用户改需求时：**先改本文件对应条款**，再改 `models`/`validate`/后端，避免只改代码导致下次对话理解回漂。

---

## 2.14 已知限制与后续可选项（非当前承诺）

| 项 | 说明 |
|----|------|
| 非 32 位 data_width | 校验直接拒绝；若要支持需端到端改模板 |
| AXI4-Lite | 已支持保守单 outstanding（AW/W 独立锁存、`wstrb` 字节通道、`bresp`/`rresp` 恒 OKAY、字对齐解码）；不做 burst / 多 outstanding / AXI4 full |
| 完整 AHB burst / HRESP ERROR | **不做**；已支持 **AHB-Lite**（`htrans`/`hsize`；`hburst` 忽略；`hresp` 恒 OKAY） |
| 保留位自动填 RES | 读路径补 0 + 注释（不单独告警空洞） |
| Struct 型 C 头（含保留 padding） | 未做；现为宏风格 |
| 文档/SVG 后端 | 明确延期 |
| Excel 十进制地址模式 | 不支持；始终 hex 数字串语义 |
| Excel `AccessType` 列 | **仅**七名；无 Fstype×Fhtype / 无短名别名 |
| cocotb / 芯片级仿真 | cocotb RTL 冒烟已做（APB + AHB-Lite + AXI4-Lite 共 14 用例，CI `sim` job）；芯片级仿真未做 |
| 未映射地址 APB PSLVERR / AHB HRESP ERROR / AXI BRESP/RRESP ERROR | 不做；`pslverr`/`hresp` 恒 OKAY，`bresp`/`rresp` 恒 OKAY |

---

## 2.15 快速命令备忘

```bash
cd rfgen
pip install -e ".[dev]"
python -m pytest tests -q
python -m regtools validate examples/access_kinds.ir.json
python -m regtools generate examples/access_kinds.ir.json --out out
python -m regtools check examples/access_kinds.ir.json --golden tests/golden/access_kinds
python -m regtools init-template -o examples/template_regs.xlsx
```

---

## 2.16 文档维护说明

| 文件 | 角色 |
|------|------|
| **`docs/PROJECT_SPEC.md`（本文件）** | 完整需求 + 架构交接；**优先改这里** |
| `docs/ACCESS_TYPES.md` | AccessType 七名准则、**为何不缩五种**、Word「读写」映射、`RF_STICKY` 硬件优先 |
| `docs/EXCEL_AUTHORING.md` | 作者踩坑点（含 AccessType 准则摘要） |
| `README.md` | 对外短用法 |
| `.cursor/rules/*.mdc` | Agent 约束摘要 |

**微调流程建议**：改本文件条款 → 改代码与测试 → 必要时同步 rules → 跑 `pytest` + examples generate。

---

*本文档沉淀自 rfgen 重构对话：旧流水线分析 → 架构设计 → Excel/IR/RTL 重构 → C 头与加强校验 → 一致性清理 → 规格交接；并纳入 Word 手册后端、手册读写显示映射、以及 `RF_STICKY` 同周期硬件置位优先等结论。*
