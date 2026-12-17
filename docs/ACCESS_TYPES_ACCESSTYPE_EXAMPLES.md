# AccessType 样例

命名准则见 [`ACCESS_TYPES.md`](./ACCESS_TYPES.md)「命名准则（硬性）」。

七名：`RF_RW` · `RF_WO` · `RF_W1C` · `RF_PULSE` · `RF_STICKY` · `EXT_STATUS` · `EXT_WT`

| 文件 | 作用 |
|------|------|
| `examples/access_kinds_accesstype.xlsx` | Excel：七种全覆盖 |
| `examples/access_kinds.ir.json` | 官方 IR + golden |
| `examples/rcc_full.xlsx` | IP：`RF_RW` + `EXT_WT` |
| `examples/sysreg.xlsx` | IP：`RF_RW` + `EXT_WT` + `RF_WO` |
| `examples/SRAMC_registers.xlsx` | IP：`RF_RW` + `EXT_WT` |

```bash
python -m regtools validate examples/access_kinds_accesstype.xlsx --name access_kinds_accesstype
python -m regtools generate examples/access_kinds_accesstype.xlsx --name access_kinds_accesstype --out out
```
