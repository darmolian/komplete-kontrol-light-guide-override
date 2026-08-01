"""Thin hidapi wrapper with useful errors for the S88 MK2."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .protocol import (
    HOST_MODE_REPORT,
    PRODUCT_ID,
    VENDOR_ID,
    make_all_off_report,
    make_off_profile_report,
)


class S88Error(RuntimeError):
    """An actionable device access error."""


def _load_hid() -> Any:
    try:
        import hid
    except ImportError as exc:
        raise S88Error(
            "The 'hidapi' package is missing. Run: py -m pip install ."
        ) from exc
    return hid


def enumerate_s88() -> list[dict[str, Any]]:
    """Return HID interfaces exposed by an attached S88 MK2."""
    hid = _load_hid()
    return list(hid.enumerate(VENDOR_ID, PRODUCT_ID))


def describe_interfaces(
    interfaces: Iterable[dict[str, Any]],
) -> list[str]:
    """Render enumeration data without exposing a device serial number."""
    lines: list[str] = []
    for index, info in enumerate(interfaces):
        product = info.get("product_string") or "Komplete Kontrol S88 MK2"
        interface = info.get("interface_number", "unknown")
        usage_page = info.get("usage_page", 0)
        usage = info.get("usage", 0)
        lines.append(
            f"[{index}] {product}; interface={interface}; "
            f"usage_page=0x{usage_page:04x}; usage=0x{usage:04x}"
        )
    return lines


class S88:
    """Open the keyboard and send volatile light-guide reports."""

    def __init__(self, path_index: int | None = None) -> None:
        self._path_index = path_index
        self._device: Any | None = None

    def open(self) -> None:
        hid = _load_hid()
        interfaces = enumerate_s88()
        if not interfaces:
            raise S88Error(
                "No Komplete Kontrol S88 MK2 was found "
                "(expected USB VID:PID 17cc:1630)."
            )

        if self._path_index is not None:
            if not 0 <= self._path_index < len(interfaces):
                raise S88Error(
                    f"Interface index {self._path_index} does not exist; "
                    f"found {len(interfaces)} interface(s)."
                )
            interfaces = [interfaces[self._path_index]]

        failures: list[str] = []
        for index, info in enumerate(interfaces):
            candidate = hid.device()
            try:
                candidate.open_path(info["path"])
                self._device = candidate
                return
            except Exception as exc:
                candidate.close()
                failures.append(f"interface {index}: {exc}")

        detail = "; ".join(failures)
        raise S88Error(
            "The S88 MK2 was detected but no HID interface could be opened. "
            "Close Komplete Kontrol/your DAW and try again. "
            f"Details: {detail}"
        )

    def close(self) -> None:
        if self._device is not None:
            self._device.close()
            self._device = None

    def __enter__(self) -> "S88":
        self.open()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _write(self, report: bytes, label: str) -> None:
        if self._device is None:
            raise S88Error("The S88 MK2 is not open.")
        try:
            written = self._device.write(report)
        except Exception as exc:
            raise S88Error(f"Could not send the {label} HID report: {exc}") from exc
        if written <= 0:
            raise S88Error(f"The keyboard rejected the {label} HID report.")

    def initialize_host_mode(self) -> None:
        self._write(HOST_MODE_REPORT, "host-mode")

    def apply_off_profile(self) -> None:
        self._write(make_off_profile_report(), "key-profile")

    def lights_off(self) -> None:
        self._write(make_all_off_report(), "light-guide")
