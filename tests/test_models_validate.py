"""Tests for IR models and validation."""

from __future__ import annotations

import pytest

from regtools.models import (
    AccessType,
    BusType,
    Field,
    HwAccess,
    Module,
    PortKind,
    Register,
    SwAccess,
    access_type_for,
    access_type_to_pair,
    parse_access_pair,
    port_kind_for_access,
)
from regtools.validate import ValidationError, ensure_valid, validate_module


def _field(
    name: str,
    msb: int,
    lsb: int,
    sw: SwAccess = SwAccess.WR,
    hw: HwAccess = HwAccess.R,
    reset: str = "0",
) -> Field:
    return Field(
        name=name,
        msb=msb,
        lsb=lsb,
        width=msb - lsb + 1,
        sw_access=sw,
        hw_access=hw,
        reset=reset,
    )


def test_parse_access_pair_supported() -> None:
    assert parse_access_pair("WR", "R") == (SwAccess.WR, HwAccess.R)
    assert parse_access_pair("W", "R") == (SwAccess.W, HwAccess.R)
    assert parse_access_pair("R", "WR") == (SwAccess.R, HwAccess.WR)
    assert parse_access_pair("WR", "WR") == (SwAccess.WR, HwAccess.WR)
    assert parse_access_pair("W1C", "R") == (SwAccess.W1C, HwAccess.R)
    assert parse_access_pair("W_PULSE", "R") == (SwAccess.W_PULSE, HwAccess.R)
    assert parse_access_pair("W1C", "WR") == (SwAccess.W1C, HwAccess.WR)


def test_parse_access_pair_rejects_bad() -> None:
    with pytest.raises(ValueError, match="unsupported"):
        parse_access_pair("R", "R")
    with pytest.raises(ValueError, match="unsupported"):
        parse_access_pair("W", "WR")
    with pytest.raises(ValueError, match="unsupported"):
        parse_access_pair("X", "R")


def test_access_type_roundtrip() -> None:
    assert access_type_to_pair(AccessType.RF_RW) == (SwAccess.WR, HwAccess.R)
    assert access_type_to_pair("EXT_WT") == (SwAccess.WR, HwAccess.WR)
    assert access_type_for(SwAccess.W1C, HwAccess.WR) is AccessType.RF_STICKY
    assert port_kind_for_access("RF_PULSE") is PortKind.RF_PULSE
    assert port_kind_for_access(AccessType.EXT_STATUS) is PortKind.EXT_STATUS
    assert AccessType.RF_RW.value == "RF_RW"
    assert PortKind.EXT_WT.value == "EXT_WT"
    with pytest.raises(ValueError, match="unsupported AccessType"):
        AccessType.parse("CONFIG")
    with pytest.raises(ValueError, match="unsupported AccessType"):
        AccessType.parse("WT")


def test_field_derived_flags() -> None:
    storage = _field("a", 7, 0, SwAccess.WR, HwAccess.R)
    assert storage.is_rf_storage_write
    assert storage.is_rf_rw
    assert not storage.is_ext_wt
    assert storage.port_kind is PortKind.RF_RW
    assert storage.access_type is AccessType.RF_RW

    write_only = _field("b", 0, 0, SwAccess.W, HwAccess.R)
    assert write_only.is_rf_storage_write
    assert write_only.reads_as_zero
    assert write_only.port_kind is PortKind.RF_WO
    assert write_only.access_type is AccessType.RF_WO

    status = _field("c", 3, 0, SwAccess.R, HwAccess.WR)
    assert status.is_ext_status
    assert status.port_kind is PortKind.EXT_STATUS
    assert status.access_type is AccessType.EXT_STATUS

    thru = _field("d", 15, 8, SwAccess.WR, HwAccess.WR)
    assert thru.is_ext_wt
    assert thru.port_kind is PortKind.EXT_WT
    assert thru.access_type is AccessType.EXT_WT

    w1c = _field("e", 0, 0, SwAccess.W1C, HwAccess.R)
    assert w1c.is_rf_w1c
    assert w1c.is_rf_storage_write
    assert w1c.port_kind is PortKind.RF_W1C
    assert w1c.access_type is AccessType.RF_W1C

    pulse = _field("f", 0, 0, SwAccess.W_PULSE, HwAccess.R)
    assert pulse.is_rf_pulse
    assert pulse.reads_as_zero
    assert pulse.port_kind is PortKind.RF_PULSE
    assert pulse.access_type is AccessType.RF_PULSE

    sticky = _field("g", 0, 0, SwAccess.W1C, HwAccess.WR)
    assert sticky.is_rf_sticky
    assert sticky.port_kind is PortKind.RF_STICKY
    assert sticky.access_type is AccessType.RF_STICKY
    assert not sticky.is_rf_storage_write


def test_register_addr_helpers() -> None:
    reg = Register(name="CTRL", base_addr=0x1000, offset=0x10, fields=[])
    assert reg.abs_addr == 0x1010
    assert reg.decode_addr(12) == 0x010
    assert reg.signal_prefix == "ctrl"
    assert not reg.has_ext_wt


def test_bit_overlap() -> None:
    reg = Register(
        name="R0",
        base_addr=0,
        offset=0,
        fields=[_field("hi", 7, 4), _field("lo", 5, 0)],
    )
    mod = Module(name="m", bus=BusType.APB, registers=[reg])
    errs = validate_module(mod)
    assert any("overlap" in e for e in errs)
    with pytest.raises(ValidationError) as ei:
        ensure_valid(mod)
    assert ei.value.errors


def test_address_collision() -> None:
    r0 = Register(name="A", base_addr=0x100, offset=0x4, fields=[_field("x", 0, 0)])
    r1 = Register(name="B", base_addr=0x100, offset=0x4, fields=[_field("y", 0, 0)])
    mod = Module(name="m", bus=BusType.AHB, registers=[r0, r1])
    errs = validate_module(mod)
    assert any("collision" in e for e in errs)


def test_width_and_range() -> None:
    bad_width = Field(
        name="w",
        msb=3,
        lsb=0,
        width=2,
        sw_access=SwAccess.WR,
        hw_access=HwAccess.R,
        reset="0",
    )
    bad_range = Field(
        name="r",
        msb=32,
        lsb=0,
        width=33,
        sw_access=SwAccess.WR,
        hw_access=HwAccess.R,
        reset="0",
    )
    mod = Module(
        name="m",
        bus=BusType.APB,
        registers=[
            Register(name="R0", base_addr=0, offset=0, fields=[bad_width]),
            Register(name="R1", base_addr=0, offset=4, fields=[bad_range]),
        ],
    )
    errs = validate_module(mod)
    assert any("width" in e for e in errs)
    assert any("outside" in e for e in errs)


def test_module_roundtrip_dict() -> None:
    mod = Module(
        name="demo",
        bus=BusType.APB,
        registers=[
            Register(
                name="CTRL",
                base_addr=0x0,
                offset=0x0,
                title="Control",
                fields=[
                    _field("STAT", 8, 8, SwAccess.R, HwAccess.WR),
                    _field("EN", 0, 0),
                ],
            )
        ],
    )
    ensure_valid(mod)
    data = mod.to_dict()
    assert set(data.keys()) == {
        "name",
        "bus",
        "data_width",
        "addr_width",
        "registers",
    }
    restored = Module.from_dict(data)
    assert restored.name == "demo"
    assert restored.bus is BusType.APB
    assert len(list(restored.all_fields())) == 2
    assert restored.registers[0].fields[0].sw_access is SwAccess.R
    assert restored.registers[0].fields[1].sw_access is SwAccess.WR


def test_reset_overflow_and_bad_hex() -> None:
    from regtools.validate import validate_report

    too_big = Field(
        name="MODE",
        msb=1,
        lsb=0,
        width=2,
        sw_access=SwAccess.WR,
        hw_access=HwAccess.R,
        reset="7",
    )
    bad_hex = Field(
        name="X",
        msb=0,
        lsb=0,
        width=1,
        sw_access=SwAccess.WR,
        hw_access=HwAccess.R,
        reset="ZZ",
    )
    mod = Module(
        name="demo",
        bus=BusType.APB,
        registers=[
            Register(name="R0", base_addr=0, offset=0, fields=[too_big]),
            Register(name="R1", base_addr=0, offset=4, fields=[bad_hex]),
        ],
    )
    report = validate_report(mod)
    assert any("does not fit" in e for e in report.errors)
    assert any("not a valid hex" in e for e in report.errors)


def test_invalid_and_duplicate_names() -> None:
    from regtools.validate import validate_report

    mod = Module(
        name="demo",
        bus=BusType.APB,
        registers=[
            Register(
                name="CTRL-1",
                base_addr=0,
                offset=0,
                fields=[
                    _field("EN", 0, 0),
                    _field("en", 1, 1),  # duplicate case-insensitive
                ],
            )
        ],
    )
    report = validate_report(mod)
    assert any("valid identifier" in e for e in report.errors)
    assert any("duplicate field" in e for e in report.errors)


def test_verilog_keyword_rejected() -> None:
    from regtools.validate import validate_report

    mod = Module(
        name="demo",
        bus=BusType.APB,
        registers=[
            Register(
                name="wire",
                base_addr=0,
                offset=0,
                fields=[_field("reg", 0, 0)],
            )
        ],
    )
    report = validate_report(mod)
    assert any("Verilog keyword" in e for e in report.errors)


def test_gap_and_order_warnings() -> None:
    from regtools.validate import validate_report

    # LSB-first order is an error (RTL read-mux assumes MSB→LSB).
    mod = Module(
        name="demo",
        bus=BusType.APB,
        registers=[
            Register(
                name="CTRL",
                base_addr=0,
                offset=0,
                fields=[
                    _field("LO", 0, 0),
                    _field("HI", 31, 31),
                ],
            )
        ],
    )
    report = validate_report(mod)
    assert any("MSB→LSB" in e for e in report.errors)

    good = Module(
        name="demo",
        bus=BusType.APB,
        registers=[
            Register(
                name="CTRL",
                base_addr=0,
                offset=0,
                fields=[
                    _field("HI", 31, 31),
                    _field("LO", 0, 0),
                ],
            )
        ],
    )
    ok = validate_report(good)
    assert ok.ok


def test_decode_address_collision() -> None:
    from regtools.validate import validate_report

    # 0x40000000 and 0x40001000 share the same low-12-bit decode (0x000).
    r0 = Register(name="A", base_addr=0x40000000, offset=0x000, fields=[_field("x", 0, 0)])
    r1 = Register(name="B", base_addr=0x40000000, offset=0x1000, fields=[_field("y", 0, 0)])
    mod = Module(name="demo", bus=BusType.APB, addr_width=12, registers=[r0, r1])
    report = validate_report(mod)
    assert any("decode-address collision" in e for e in report.errors)


def test_data_width_must_be_32() -> None:
    from regtools.validate import validate_report

    mod = Module(
        name="demo",
        bus=BusType.APB,
        data_width=16,
        registers=[
            Register(name="R0", base_addr=0, offset=0, fields=[_field("x", 0, 0)])
        ],
    )
    report = validate_report(mod)
    assert any("data_width must be 32" in e for e in report.errors)
