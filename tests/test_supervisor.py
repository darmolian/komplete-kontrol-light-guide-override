import sys
import tempfile
import threading
from pathlib import Path
import unittest
from unittest.mock import patch
import uuid


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import nihia_supervisor as supervisor_module


class FakeFridaObject:
    def __init__(self, name: str, calls: list[str]) -> None:
        self.name = name
        self.calls = calls

    def unload(self) -> None:
        self.calls.append(f"{self.name}.unload")

    def detach(self) -> None:
        self.calls.append(f"{self.name}.detach")


class FakeSupervisor:
    def __init__(self) -> None:
        self.stop_event = threading.Event()


class SupervisorTests(unittest.TestCase):
    def test_log_records_process_and_instance_identity(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.log"
            log = supervisor_module.Log(path, instance_id="test-instance")

            log.write("message")

            content = path.read_text(encoding="utf-8")
            self.assertIn(f"pid={log.process_id}", content)
            self.assertIn("instance=test-instance", content)
            self.assertIn("message", content)

    def test_named_mutex_rejects_a_duplicate_owner(self) -> None:
        name = rf"Local\S88Mk2LightsTest-{uuid.uuid4().hex}"
        first = supervisor_module.SupervisorMutex.try_acquire(name)
        self.assertIsNotNone(first)
        try:
            duplicate = supervisor_module.SupervisorMutex.try_acquire(name)
            self.assertIsNone(duplicate)
        finally:
            first.close()

        replacement = supervisor_module.SupervisorMutex.try_acquire(name)
        self.assertIsNotNone(replacement)
        replacement.close()

    def test_duplicate_main_exits_before_frida_or_hid_work(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            hook = root / "hook.js"
            helper = root / "helper.exe"
            log = root / "test.log"
            hook.touch()
            helper.touch()

            with (
                patch.object(
                    supervisor_module.SupervisorMutex,
                    "try_acquire",
                    return_value=None,
                ),
                patch.object(supervisor_module.WindowHost, "run") as run_window,
            ):
                result = supervisor_module.main(
                    [
                        "--hook-path",
                        str(hook),
                        "--helper-path",
                        str(helper),
                        "--log-path",
                        str(log),
                    ]
                )

            self.assertEqual(result, 0)
            run_window.assert_not_called()
            self.assertIn(
                "exiting without Frida or HID activity",
                log.read_text(encoding="utf-8"),
            )

    def test_stop_request_targets_every_supervisor_window(self) -> None:
        windows = [101, 202, 303]
        with (
            patch.object(
                supervisor_module,
                "find_supervisor_windows",
                return_value=windows,
            ),
            patch.object(supervisor_module, "post_stop_to_windows") as post_stop,
        ):
            result = supervisor_module.request_existing_supervisor_stop()

        self.assertEqual(result, 0)
        post_stop.assert_called_once_with(windows)

    def test_stop_posts_close_to_every_window(self) -> None:
        calls: list[tuple[int, int, int, int]] = []

        def post_message(hwnd: int, message: int, wparam: int, lparam: int) -> int:
            calls.append((hwnd, message, wparam, lparam))
            return 1

        supervisor_module.post_stop_to_windows([101, 202, 303], post_message)

        self.assertEqual(
            calls,
            [
                (101, supervisor_module.WM_CLOSE, 0, 0),
                (202, supervisor_module.WM_CLOSE, 0, 0),
                (303, supervisor_module.WM_CLOSE, 0, 0),
            ],
        )

    def test_stop_request_reports_no_supervisor(self) -> None:
        with patch.object(
            supervisor_module,
            "find_supervisor_windows",
            return_value=[],
        ):
            self.assertEqual(supervisor_module.request_existing_supervisor_stop(), 1)

    def test_detach_unloads_script_before_detaching_session(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            log = supervisor_module.Log(Path(directory) / "test.log")
            worker = supervisor_module.FridaSupervisor(
                Path("hook.js"),
                Path("helper.exe"),
                log,
                threading.Event(),
                5,
                2,
            )
            calls: list[str] = []
            worker.script = FakeFridaObject("script", calls)
            worker.session = FakeFridaObject("session", calls)

            worker._detach()

            self.assertEqual(calls, ["script.unload", "session.detach"])
            self.assertIsNone(worker.script)
            self.assertIsNone(worker.session)

    def test_canceled_end_session_does_not_stop_supervisor(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            log = supervisor_module.Log(Path(directory) / "test.log")
            fake = FakeSupervisor()
            host = supervisor_module.WindowHost(fake, log)

            self.assertEqual(
                host._window_proc(0, supervisor_module.WM_QUERYENDSESSION, 0, 0),
                1,
            )
            self.assertFalse(fake.stop_event.is_set())

            self.assertEqual(
                host._window_proc(0, supervisor_module.WM_ENDSESSION, 0, 0),
                0,
            )
            self.assertFalse(fake.stop_event.is_set())


if __name__ == "__main__":
    unittest.main()
