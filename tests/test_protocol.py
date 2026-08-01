import unittest

from s88lights.protocol import (
    HOST_MODE_REPORT,
    KEY_PROFILE_REPORT_ID,
    KEY_PROFILE_ZONE_COUNT,
    LIGHT_GUIDE_PAYLOAD_SIZE,
    LIGHT_GUIDE_REPORT_ID,
    make_all_off_report,
    make_off_profile_report,
)


class ProtocolTests(unittest.TestCase):
    def test_host_mode_report(self) -> None:
        self.assertEqual(HOST_MODE_REPORT, bytes((0xA0, 0x00, 0x00)))

    def test_all_off_report_shape_and_contents(self) -> None:
        report = make_all_off_report()
        self.assertEqual(len(report), LIGHT_GUIDE_PAYLOAD_SIZE + 1)
        self.assertEqual(report[0], LIGHT_GUIDE_REPORT_ID)
        self.assertEqual(set(report[1:]), {0})

    def test_off_profile_sets_up_and_down_off(self) -> None:
        report = make_off_profile_report()
        self.assertEqual(len(report), 1 + (8 * KEY_PROFILE_ZONE_COUNT))
        self.assertEqual(report[0], KEY_PROFILE_REPORT_ID)
        self.assertEqual(report[5], 0)
        self.assertEqual(report[6], 0)


if __name__ == "__main__":
    unittest.main()
