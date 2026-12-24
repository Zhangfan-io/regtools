"""UVM 1.2 register abstraction layer (RAL) backend."""

from regtools.backends.ral.emitter import (
    UVM_ACCESS,
    UVM_IS_RAND,
    UVM_VOLATILE,
    field_individually_accessible,
    generate_ral,
    ral_block_name,
    ral_filename,
    ral_package_name,
    ral_reg_class_name,
    register_map_rights,
)

__all__ = [
    "UVM_ACCESS",
    "UVM_VOLATILE",
    "UVM_IS_RAND",
    "field_individually_accessible",
    "generate_ral",
    "ral_block_name",
    "ral_filename",
    "ral_package_name",
    "ral_reg_class_name",
    "register_map_rights",
]
