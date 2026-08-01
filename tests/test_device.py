import unittest
from unittest.mock import patch

from s88lights.device import S88, S88Error
from s88lights.protocol import (
    HOST_MODE_REPORT,
    make_all_off_report,
    make_off_profile_report,
)


class FakeDevice:
    def __init__(self) -> None:
        self.path = None
        self.reports: list[bytes] = []
        self.closed = False

    def open_path(self, path: bytes) -> None:
        self.path = path

    def write(self, report: bytes) -> int:
        self.reports.append(bytes(report))
        return len(report)

    def close(self) -> None:
        self.closed = True


class FakeHid:
    def __init__(self, interfaces: list[dict]) -> None:
        self.interfaces = interfaces
        self.created: list[FakeDevice] = []

    def enumerate(self, _vendor_id: int, _product_id: int) -> list[dict]:
        return self.interfaces

    def device(self) -> FakeDevice:
        result = FakeDevice()
        self.created.append(result)
        return result


class DeviceTests(unittest.TestCase):
    def test_sends_init_then_exact_off_frame(self) -> None:
        hid = FakeHid([{"path": b"fake-path"}])
        with patch("s88lights.device._load_hid", return_value=hid):
            with S88() as keyboard:
                keyboard.initialize_host_mode()
                keyboard.apply_off_profile()
                keyboard.lights_off()

        self.assertEqual(
            hid.created[0].reports,
            [
                HOST_MODE_REPORT,
                make_off_profile_report(),
                make_all_off_report(),
            ],
        )
        self.assertTrue(hid.created[0].closed)

    def test_reports_missing_keyboard(self) -> None:
        hid = FakeHid([])
        with patch("s88lights.device._load_hid", return_value=hid):
            with self.assertRaisesRegex(S88Error, "No Komplete Kontrol"):
                S88().open()


if __name__ == "__main__":
    unittest.main()
