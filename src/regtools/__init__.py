"""regtools — Excel → IR → Verilog / C-header register compiler."""

from __future__ import annotations

__version__ = "1.2.0"

from .load import expand_inputs, load_module
from .models import (
    SUPPORTED_ACCESS_PAIRS,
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
    port_kind_for,
    port_kind_for_access,
)
from .validate import (
    ValidationError,
    ValidationReport,
    ensure_valid,
    validate_module,
    validate_report,
)

__all__ = [
    "__version__",
    "AccessType",
    "BusType",
    "SwAccess",
    "HwAccess",
    "PortKind",
    "Field",
    "Register",
    "Module",
    "SUPPORTED_ACCESS_PAIRS",
    "parse_access_pair",
    "access_type_for",
    "access_type_to_pair",
    "port_kind_for",
    "port_kind_for_access",
    "ValidationError",
    "ValidationReport",
    "validate_module",
    "validate_report",
    "ensure_valid",
    "load_module",
    "expand_inputs",
]
