"""Handbook (Word) display labels for AccessType — not Excel aliases."""

from __future__ import annotations

from regtools.models import AccessType, Field

# Doc-facing 读写 labels (Excel / C / Verilog still use AccessType seven names).
#
#   RF_RW      → R/W
#   EXT_WT     → R/W*   (* = write-through, value outside RF)
#   EXT_STATUS → R
#   RF_W1C     → W1C
#   RF_STICKY  → W1C    (RTL: HW set wins over SW clear)
#   RF_WO      → W
#   RF_PULSE   → W
#
HANDBOOK_ACCESS: dict[AccessType, str] = {
    AccessType.RF_RW: "R/W",
    AccessType.EXT_WT: "R/W*",
    AccessType.EXT_STATUS: "R",
    AccessType.RF_W1C: "W1C",
    AccessType.RF_STICKY: "W1C",
    AccessType.RF_WO: "W",
    AccessType.RF_PULSE: "W",
}

HANDBOOK_RESERVED_ACCESS = "R"

HANDBOOK_ACCESS_NOTE = (
    "读写约定：R/W 普通配置；R/W* 写透传（值在外部）；"
    "R 只读状态；W 只写（含脉冲）；W1C 写 1 清"
    "（RF_STICKY：同周期硬件置位优先于软件清除）。"
)


def handbook_access(field: Field) -> str:
    return HANDBOOK_ACCESS[field.access_type]
