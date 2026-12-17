# 字段访问类型（AccessType / PortKind）

## 命名准则（硬性）

1. **只有七种类型**，名称固定为：  
   `RF_RW` · `RF_WO` · `RF_W1C` · `RF_PULSE` · `RF_STICKY` · `EXT_STATUS` · `EXT_WT`
2. **全局同名**：Excel `AccessType` 列、C 头字段注释、Verilog 相关注释、`AccessType` / `PortKind` 枚举成员与 `.value` **必须是同一字符串**，禁止再维护第二套 Excel 短名（如 `RW`/`WT`/`CONFIG`）。Word 手册「读写」列使用**显示映射**（见下），不等于改 Excel 词汇表。
3. **不做兼容别名**：解析器只接受上述七名；不接受 `Fstype`×`Fhtype`、不接受历史短名映射。需要扩展类型时，先改本准则与 [`PROJECT_SPEC.md`](./PROJECT_SPEC.md)，再改 `models` / 前端 / 后端，保持单点词汇表。
4. **IR 内部**仍用 `sw_access` / `hw_access`（`WR`/`W`/`R`/…）存盘；那是实现细节，**不是**作者可见命名，不得拿来当 Excel 列或注释标签。

| AccessType | 一句话 | IR `(sw, hw)` |
|------------|--------|---------------|
| `RF_RW` | 普通配置；值在 RF；软件可读写 | WR, R |
| `RF_WO` | 只写；读回 0；值在 RF | W, R |
| `RF_W1C` | 软件写 1 清；值在 RF | W1C, R |
| `RF_PULSE` | 写后单周期脉冲；读回 0 | W_PULSE, R |
| `RF_STICKY` | 外部 `*_set` 置位 + 软件写 1 清；**同周期硬件置位优先** | W1C, WR |
| `EXT_STATUS` | 纯状态从外部进；RF 只读 | R, WR |
| `EXT_WT` | 写透传；值在外部；RF 出 `*_sel`/`*_wen`/`*_wrdata` | WR, WR |

代码来源：`regtools.models`。样例：`examples/access_kinds_accesstype.xlsx`。

## 前缀含义

| 前缀 | 谁拥有值 | RegFile |
|------|----------|---------|
| `RF_*` | 寄存器堆 flop | 写逻辑 + 读 mux |
| `EXT_*` | 外部 fabric | 读回；`EXT_WT` 另出写选通 |

## C 头注释样例

```c
/* CTRL.EN [0:0] RF_RW reset=0x0 - Enable */
/* IRQ.FLAG [0:0] RF_W1C reset=0x0 */
/* STATUS.BUSY [0:0] EXT_STATUS reset=0x0 */
/* WT.DATA [7:0] EXT_WT reset=0x0 */
```

`RF_W1C` / `RF_STICKY` → `_Clr`；`EXT_STATUS` 仅 `_Get`；其余有 `_Set`。  
`EXT_WT` 下游必须用 `*_wen`，不要单靠 `*_sel`。

---

## 设计结论：两套视角（勿混）

手册读者关心「能不能读/写/清」；作者与生成器关心「值在哪、有哪些端口」。  
因此 **AccessType 七名保留在 Excel / IR / RTL / C**；**Word「读写」列只做显示映射**，不要把七名原样印进手册，也不要把手册短名反写进 Excel。

读者侧大致五类心智（配置 / 标志 / W1C / 只写·脉冲 / 透传）对应下面映射表；**不等于**把 AccessType 缩成五种。

### 为何不把 AccessType 缩成五种

| 若合并 | 会丢什么 |
|--------|----------|
| `RF_WO` ↔ `RF_PULSE` | 保持写 vs 单周期脉冲，RTL 不同 |
| `RF_W1C` ↔ `RF_STICKY` | 有无外部 `*_set`，RTL 不同 |
| `RF_RW` ↔ `EXT_WT` | 值在 RF vs 外部；有无 `*_wen` |
| `EXT_STATUS` 与其它 | 纯外部只读，无 RF 写逻辑 |

作者侧七种继续；手册侧用 5 个读写标签覆盖即可。

---

## Word 手册「读写」显示映射

实现：`regtools.handbook`（`HANDBOOK_ACCESS` / `handbook_access`）。  
文首打印 `HANDBOOK_ACCESS_NOTE`。

| AccessType | 手册读写 | 读者理解 |
|------------|----------|----------|
| `RF_RW` | `R/W` | 普通配置 |
| `EXT_WT` | `R/W*` | 可读写，但写透传（值在外部）；`*` 区分于 `RF_RW` |
| `EXT_STATUS` | `R` | 标志 / 状态，只读 |
| `RF_W1C` | `W1C` | 写 1 清 |
| `RF_STICKY` | `W1C` | 写 1 清；细节见下节硬件优先 |
| `RF_WO` | `W` | 只写（读回 0） |
| `RF_PULSE` | `W` | 只写脉冲（读回 0）；脉冲语义写在功能/说明 |
| （空位 Reserved） | `R` | 必须保持复位值 |

**刻意选择**：`EXT_WT` 写 `R/W*` 而不是单独的 `WT`，手册更贴近常见芯片手册；用 `*` 提醒透传，避免与普通 `R/W` 完全无法区分。

Excel / 解析器 **禁止** 把 `R/W`、`R/W*`、`W1C` 等当作 `AccessType` 输入。

---

## `RF_STICKY`：同周期硬件置位优先

更新公式（Verilog）：

```text
q <= (q & ~clr) | set;
```

同周期 `set` 与 `clr` 均为 1 时，**硬件置位赢**（清零不能盖掉本次置位）。

旧式 `(q | set) & ~clr` 会让软件清零优先，已废弃。

C 头仍为 `_Clr`；手册读写列仍为 `W1C`（与 `RF_W1C` 相同标签；硬件优先写在文首说明与本准则）。
