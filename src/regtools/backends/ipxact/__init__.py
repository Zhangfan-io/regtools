"""IP-XACT 1685-2014 component (memoryMap) export backend."""

from regtools.backends.ipxact.emitter import (
    DEFAULT_LIBRARY,
    DEFAULT_MEMORY_MAP_NAME,
    DEFAULT_VENDOR,
    DEFAULT_VERSION,
    IPXACT_FIELD_ACCESS,
    IPXACT_NS,
    IPXACT_VOLATILE,
    IPXACT_W1C,
    SCHEMA_LOCATION,
    XSI_NS,
    IpxactVlnv,
    generate_ipxact,
    ipxact_filename,
    register_access,
)

__all__ = [
    "DEFAULT_LIBRARY",
    "DEFAULT_MEMORY_MAP_NAME",
    "DEFAULT_VENDOR",
    "DEFAULT_VERSION",
    "IPXACT_FIELD_ACCESS",
    "IPXACT_NS",
    "IPXACT_VOLATILE",
    "IPXACT_W1C",
    "SCHEMA_LOCATION",
    "XSI_NS",
    "IpxactVlnv",
    "generate_ipxact",
    "ipxact_filename",
    "register_access",
]
