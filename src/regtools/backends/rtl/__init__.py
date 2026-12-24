"""Verilog register-file RTL backend."""

from regtools.backends.rtl.emitter import (
    LogicPort,
    build_logic_ports,
    build_module_ports,
    build_module_parameters,
    generate_verilog,
    rtl_modules_for_emit,
    verilog_filename,
    verilog_module_name,
)
from regtools.backends.rtl.verilog_header import generate_verilog_header, vh_filename

__all__ = [
    "LogicPort",
    "build_logic_ports",
    "build_module_ports",
    "build_module_parameters",
    "generate_verilog",
    "generate_verilog_header",
    "rtl_modules_for_emit",
    "verilog_filename",
    "verilog_module_name",
    "vh_filename",
]
