import sys
import tempfile
import threading
from pathlib import Path
import unittest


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
