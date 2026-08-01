"""Known HID constants and report construction for the S-Series MK2."""

from __future__ import annotations

VENDOR_ID = 0x17CC
PRODUCT_ID = 0x1630

HOST_MODE_REPORT = bytes((0xA0, 0x00, 0x00))
KEY_PROFILE_REPORT_ID = 0xA4
KEY_PROFILE_ZONE_COUNT = 16
LIGHT_GUIDE_REPORT_ID = 0x81
LIGHT_GUIDE_PAYLOAD_SIZE = 249
OFF_COLOR = 0x00


def make_all_off_report() -> bytes:
    """Return a fixed-length MK2 light-guide frame with every value off."""
    return bytes((LIGHT_GUIDE_REPORT_ID,)) + bytes(
        (OFF_COLOR,) * LIGHT_GUIDE_PAYLOAD_SIZE
    )


def make_off_profile_report() -> bytes:
    """Return the MK2 key profile with key-up and key-down set to OFF.

    Report 0xA4 contains sixteen eight-byte key-zone records. The first record
    is the active default zone in the observed MK2 MIDI template. Bytes 5 and 6
    of the complete report are its key-up and key-down palette values.
    """
    off_zone = bytes((0x7F, 0x00, 0x00, 0x33, OFF_COLOR, OFF_COLOR, 0x00, 0x00))
    unused_zone = bytes((0x7F, 0x00, 0x00, 0x33, 0x2C, 0x2E, 0x00, 0x00))
    return (
        bytes((KEY_PROFILE_REPORT_ID,))
        + off_zone
        + unused_zone * (KEY_PROFILE_ZONE_COUNT - 1)
    )
