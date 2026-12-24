"""Typed intermediate representation for register modules."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterator


class BusType(Enum):
    APB = "apb"
    AHB = "ahb"
    AXI4LITE = "axi4lite"

    @classmethod
    def parse(cls, value: str | BusType) -> BusType:
        if isinstance(value, cls):
            return value
        key = str(value).strip().lower().replace("_", "-")
        # AXI4-Lite is spelled several ways in the wild; all canonicalize to
        # BusType.AXI4LITE (``axi4lite``). AHB aliases stay accepted as before.
        aliases = {
            "apb": cls.APB,
            "ahb": cls.AHB,
            "ahb-lite": cls.AHB,
            "ahblite": cls.AHB,
            "axi4lite": cls.AXI4LITE,
            "axi4-lite": cls.AXI4LITE,
            "axi-lite": cls.AXI4LITE,
            "axil": cls.AXI4LITE,
            "axilite": cls.AXI4LITE,
            "axi4-lite-slave": cls.AXI4LITE,
            "axi4": cls.AXI4LITE,
            "axi": cls.AXI4LITE,
        }
        if key in aliases:
            return aliases[key]
        raise ValueError(
            f"unsupported bus: {value!r} "
            "(use apb|ahb|axi4lite; AXI4-Lite aliases: axi4-lite, axil)"
        )


class SwAccess(Enum):
    """Software (bus) access — IR storage values only."""

    R = "R"
    W = "W"
    WR = "WR"
    W1C = "W1C"
    W_PULSE = "W_PULSE"

    @classmethod
    def parse(cls, value: str | SwAccess) -> SwAccess:
        if isinstance(value, cls):
            return value
        key = str(value).strip().upper().replace(" ", "")
        try:
            return cls(key)
        except ValueError as exc:
            raise ValueError(f"unsupported sw_access: {value!r}") from exc


class HwAccess(Enum):
    """Hardware-side access — IR storage values only."""

    R = "R"
    WR = "WR"

    @classmethod
    def parse(cls, value: str | HwAccess) -> HwAccess:
        if isinstance(value, cls):
            return value
        key = str(value).strip().upper().replace(" ", "")
        try:
            return cls(key)
        except ValueError as exc:
            raise ValueError(f"unsupported hw_access: {value!r}") from exc


class AccessType(Enum):
    """Canonical access type — same seven names everywhere.

    Excel ``AccessType``, C/Verilog/Word labels, and ``PortKind`` all use:

    ``RF_RW``, ``RF_WO``, ``RF_W1C``, ``RF_PULSE``, ``RF_STICKY``,
    ``EXT_STATUS``, ``EXT_WT``.
    """

    RF_RW = "RF_RW"
    RF_WO = "RF_WO"
    RF_W1C = "RF_W1C"
    RF_PULSE = "RF_PULSE"
    RF_STICKY = "RF_STICKY"
    EXT_STATUS = "EXT_STATUS"
    EXT_WT = "EXT_WT"

    @classmethod
    def parse(cls, value: str | AccessType) -> AccessType:
        if isinstance(value, cls):
            return value
        key = str(value).strip().upper().replace(" ", "").replace("-", "_")
        try:
            return cls(key)
        except ValueError as exc:
            raise ValueError(
                f"unsupported AccessType: {value!r} "
                f"(use RF_RW|RF_WO|RF_W1C|RF_PULSE|RF_STICKY|EXT_STATUS|EXT_WT)"
            ) from exc


class PortKind(Enum):
    """RTL ownership / port shape — same seven names as AccessType.

    - ``RF_*``: flop lives in the regfile.
    - ``EXT_*``: value lives outside; RF wires read-back and/or write strobes.
    """

    RF_RW = "RF_RW"
    RF_WO = "RF_WO"
    RF_W1C = "RF_W1C"
    RF_PULSE = "RF_PULSE"
    RF_STICKY = "RF_STICKY"
    EXT_STATUS = "EXT_STATUS"
    EXT_WT = "EXT_WT"


SUPPORTED_ACCESS_PAIRS: frozenset[tuple[SwAccess, HwAccess]] = frozenset(
    {
        (SwAccess.WR, HwAccess.R),
        (SwAccess.W, HwAccess.R),
        (SwAccess.R, HwAccess.WR),
        (SwAccess.WR, HwAccess.WR),
        (SwAccess.W1C, HwAccess.R),
        (SwAccess.W_PULSE, HwAccess.R),
        (SwAccess.W1C, HwAccess.WR),
    }
)

# AccessType ↔ IR (sw, hw) ↔ PortKind (1:1 names)
_ACCESS_TYPE_TABLE: dict[AccessType, tuple[SwAccess, HwAccess, PortKind]] = {
    AccessType.RF_RW: (SwAccess.WR, HwAccess.R, PortKind.RF_RW),
    AccessType.RF_WO: (SwAccess.W, HwAccess.R, PortKind.RF_WO),
    AccessType.EXT_STATUS: (SwAccess.R, HwAccess.WR, PortKind.EXT_STATUS),
    AccessType.RF_W1C: (SwAccess.W1C, HwAccess.R, PortKind.RF_W1C),
    AccessType.RF_PULSE: (SwAccess.W_PULSE, HwAccess.R, PortKind.RF_PULSE),
    AccessType.RF_STICKY: (SwAccess.W1C, HwAccess.WR, PortKind.RF_STICKY),
    AccessType.EXT_WT: (SwAccess.WR, HwAccess.WR, PortKind.EXT_WT),
}

_PAIR_TO_ACCESS: dict[tuple[SwAccess, HwAccess], AccessType] = {
    (sw, hw): at for at, (sw, hw, _) in _ACCESS_TYPE_TABLE.items()
}


def parse_access_pair(sw: str | SwAccess, hw: str | HwAccess) -> tuple[SwAccess, HwAccess]:
    """Parse IR sw/hw access into a supported pair."""
    sw_a = SwAccess.parse(sw)
    hw_a = HwAccess.parse(hw)
    if (sw_a, hw_a) not in SUPPORTED_ACCESS_PAIRS:
        raise ValueError(
            f"unsupported access pair sw={sw!r}, hw={hw!r} "
            f"(normalized sw={sw_a.value}, hw={hw_a.value})"
        )
    return sw_a, hw_a


def access_type_for(sw: SwAccess, hw: HwAccess) -> AccessType:
    try:
        return _PAIR_TO_ACCESS[(sw, hw)]
    except KeyError as exc:
        raise ValueError(f"no AccessType for sw={sw.value}, hw={hw.value}") from exc


def access_type_to_pair(access: AccessType | str) -> tuple[SwAccess, HwAccess]:
    at = AccessType.parse(access)
    sw, hw, _ = _ACCESS_TYPE_TABLE[at]
    return sw, hw


def port_kind_for(sw: SwAccess, hw: HwAccess) -> PortKind:
    try:
        return _ACCESS_TYPE_TABLE[access_type_for(sw, hw)][2]
    except (KeyError, ValueError) as exc:
        raise ValueError(f"no port kind for sw={sw.value}, hw={hw.value}") from exc


def port_kind_for_access(access: AccessType | str) -> PortKind:
    at = AccessType.parse(access)
    return _ACCESS_TYPE_TABLE[at][2]


@dataclass
class Field:
    name: str
    msb: int
    lsb: int
    width: int
    sw_access: SwAccess
    hw_access: HwAccess
    reset: str
    function: str | None = None
    description: str | None = None
    # 1-based Excel row when loaded from spreadsheet (for diagnostics)
    source_row: int | None = None

    def signal_name(self, reg_name: str) -> str:
        """Verilog / RTL signal: ``{reg}_{field}``.lower()."""
        return f"{reg_name}_{self.name}".lower()

    @property
    def port_kind(self) -> PortKind:
        return port_kind_for(self.sw_access, self.hw_access)

    @property
    def access_type(self) -> AccessType:
        return access_type_for(self.sw_access, self.hw_access)

    @property
    def is_rf_rw(self) -> bool:
        return self.port_kind is PortKind.RF_RW

    @property
    def is_rf_storage_write(self) -> bool:
        """Needs an always-block SW write inside the regfile (RF_RW/WO/W1C/PULSE)."""
        return self.port_kind in (
            PortKind.RF_RW,
            PortKind.RF_WO,
            PortKind.RF_W1C,
            PortKind.RF_PULSE,
        )

    @property
    def is_rf_wo(self) -> bool:
        return self.port_kind is PortKind.RF_WO

    @property
    def is_rf_w1c(self) -> bool:
        return self.port_kind is PortKind.RF_W1C

    @property
    def is_rf_pulse(self) -> bool:
        return self.port_kind is PortKind.RF_PULSE

    @property
    def is_ext_status(self) -> bool:
        return self.port_kind is PortKind.EXT_STATUS

    @property
    def is_rf_sticky(self) -> bool:
        return self.port_kind is PortKind.RF_STICKY

    @property
    def is_ext_wt(self) -> bool:
        """Fabric owns value; RF only emits write strobes + read-back."""
        return self.port_kind is PortKind.EXT_WT

    @property
    def reads_as_zero(self) -> bool:
        return self.is_rf_wo or self.is_rf_pulse


@dataclass
class Register:
    name: str
    base_addr: int
    offset: int
    title: str | None = None
    description: str | None = None
    fields: list[Field] = field(default_factory=list)
    # Set by Excel frontend when BaseAddr/OffsetAddr came from a numeric cell.
    # Not serialized to IR JSON.
    addr_from_numeric_cell: bool = False
    # Excel row of first field (diagnostics for address warnings).
    source_row: int | None = None

    @property
    def abs_addr(self) -> int:
        return self.base_addr + self.offset

    def decode_addr(self, addr_width: int = 12) -> int:
        """Bus decode address: low ``addr_width`` bits of absolute address."""
        return self.abs_addr & ((1 << addr_width) - 1)

    @property
    def has_ext_wt(self) -> bool:
        return any(f.is_ext_wt for f in self.fields)

    @property
    def signal_prefix(self) -> str:
        return self.name.lower()


@dataclass
class Module:
    name: str
    bus: BusType
    registers: list[Register]
    data_width: int = 32
    addr_width: int = 12

    def all_fields(self) -> Iterator[tuple[Register, Field]]:
        for reg in self.registers:
            for fld in reg.fields:
                yield reg, fld

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "bus": self.bus.value,
            "data_width": self.data_width,
            "addr_width": self.addr_width,
            "registers": [
                {
                    "name": r.name,
                    "base_addr": r.base_addr,
                    "offset": r.offset,
                    "title": r.title,
                    "description": r.description,
                    "fields": [
                        {
                            "name": f.name,
                            "msb": f.msb,
                            "lsb": f.lsb,
                            "width": f.width,
                            "sw_access": f.sw_access.value,
                            "hw_access": f.hw_access.value,
                            "reset": f.reset,
                            "function": f.function,
                            "description": f.description,
                            **(
                                {"source_row": f.source_row}
                                if f.source_row is not None
                                else {}
                            ),
                        }
                        for f in r.fields
                    ],
                }
                for r in self.registers
            ],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Module:
        registers: list[Register] = []
        for r in data.get("registers", []):
            fields = [
                Field(
                    name=f["name"],
                    msb=int(f["msb"]),
                    lsb=int(f["lsb"]),
                    width=int(f["width"]),
                    sw_access=SwAccess.parse(f["sw_access"]),
                    hw_access=HwAccess.parse(f["hw_access"]),
                    reset=str(f["reset"]),
                    function=f.get("function"),
                    description=f.get("description"),
                    source_row=(
                        int(f["source_row"]) if f.get("source_row") is not None else None
                    ),
                )
                for f in r.get("fields", [])
            ]
            registers.append(
                Register(
                    name=r["name"],
                    base_addr=int(r["base_addr"]),
                    offset=int(r["offset"]),
                    title=r.get("title"),
                    description=r.get("description"),
                    fields=fields,
                )
            )
        return cls(
            name=data["name"],
            bus=BusType.parse(data["bus"]),
            registers=registers,
            data_width=int(data.get("data_width", 32)),
            addr_width=int(data.get("addr_width", 12)),
        )
