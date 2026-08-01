"""Native Instruments Komplete Kontrol S88 MK2 light-guide control."""

from .protocol import (
    PRODUCT_ID,
    VENDOR_ID,
    make_all_off_report,
    make_off_profile_report,
)

__all__ = [
    "PRODUCT_ID",
    "VENDOR_ID",
    "make_all_off_report",
    "make_off_profile_report",
]
