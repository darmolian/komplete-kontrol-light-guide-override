"""Windowed Frida supervisor with explicit Windows shutdown cleanup."""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import threading
import time
from typing import Any, Callable
import uuid


WINDOW_CLASS = "S88Mk2LightsSupervisorWindow"
WINDOW_TITLE = "S88 MK2 NIHostIntegrationAgent Light Override Supervisor"
MUTEX_NAME = r"Local\S88Mk2LightsSupervisor"
PROCESS_NAME = "NIHostIntegrationAgent.exe"

WM_CLOSE = 0x0010
WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016
WM_DESTROY = 0x0002
WM_APP_WORKER_DONE = 0x8001

UOI_NAME = 2
DESKTOP_READOBJECTS = 0x0001
CREATE_NO_WINDOW = 0x08000000
TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
ERROR_ALREADY_EXISTS = 183

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

user32.DefWindowProcW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.DestroyWindow.restype = wintypes.BOOL
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.restype = ctypes.c_ssize_t
user32.FindWindowExW.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
]
user32.FindWindowExW.restype = wintypes.HWND
user32.GetMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
]
user32.GetMessageW.restype = wintypes.BOOL
user32.PostMessageW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
user32.PostMessageW.restype = wintypes.BOOL
user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.RegisterClassW.argtypes = [wintypes.LPVOID]
user32.RegisterClassW.restype = wintypes.ATOM
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.TranslateMessage.restype = wintypes.BOOL
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.ReleaseMutex.argtypes = [wintypes.HANDLE]
kernel32.ReleaseMutex.restype = wintypes.BOOL


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(PROCESSENTRY32W),
]
kernel32.Process32FirstW.restype = wintypes.BOOL
kernel32.Process32NextW.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(PROCESSENTRY32W),
]
kernel32.Process32NextW.restype = wintypes.BOOL


class Log:
    def __init__(self, path: Path, instance_id: str | None = None) -> None:
        self.path = path
        self.process_id = os.getpid()
        self.instance_id = instance_id or uuid.uuid4().hex[:8]
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, message: str) -> None:
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with self._lock, self.path.open("a", encoding="utf-8") as stream:
            stream.write(
                f"[{timestamp}] [pid={self.process_id} instance={self.instance_id}] "
                f"{message}\n"
            )


class SupervisorMutex:
    """Own the per-session singleton boundary for all Frida and HID work."""

    def __init__(self, handle: int) -> None:
        self.handle: int | None = handle

    @classmethod
    def try_acquire(cls, name: str = MUTEX_NAME) -> SupervisorMutex | None:
        ctypes.set_last_error(0)
        handle = kernel32.CreateMutexW(None, True, name)
        error = ctypes.get_last_error()
        if not handle:
            raise ctypes.WinError(error)
        if error == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return None
        return cls(handle)

    def close(self) -> None:
        if self.handle is None:
            return
        handle, self.handle = self.handle, None
        kernel32.ReleaseMutex(handle)
        kernel32.CloseHandle(handle)


def interactive_desktop_ready() -> bool:
    user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    user32.OpenInputDesktop.restype = wintypes.HANDLE
    user32.GetUserObjectInformationW.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    user32.GetUserObjectInformationW.restype = wintypes.BOOL
    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    user32.CloseDesktop.restype = wintypes.BOOL
    user32.GetShellWindow.restype = wintypes.HWND

    desktop = user32.OpenInputDesktop(0, False, DESKTOP_READOBJECTS)
    if not desktop:
        return False

    try:
        name = ctypes.create_unicode_buffer(256)
        required = wintypes.DWORD()
        if not user32.GetUserObjectInformationW(
            desktop,
            UOI_NAME,
            name,
            ctypes.sizeof(name),
            ctypes.byref(required),
        ):
            return False
        return name.value.casefold() == "default" and bool(user32.GetShellWindow())
    finally:
        user32.CloseDesktop(desktop)


def find_process_id(executable_name: str) -> int | None:
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == INVALID_HANDLE_VALUE:
        raise ctypes.WinError(ctypes.get_last_error())

    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        if not kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            return None

        matching_ids: list[int] = []
        while True:
            if entry.szExeFile.casefold() == executable_name.casefold():
                matching_ids.append(entry.th32ProcessID)
            if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                break
        return min(matching_ids) if matching_ids else None
    finally:
        kernel32.CloseHandle(snapshot)


class FridaSupervisor:
    def __init__(
        self,
        hook_path: Path,
        helper_path: Path,
        log: Log,
        stop_event: threading.Event,
        retry_seconds: float,
        desktop_poll_seconds: float,
    ) -> None:
        self.hook_path = hook_path
        self.helper_path = helper_path
        self.log = log
        self.stop_event = stop_event
        self.retry_seconds = retry_seconds
        self.desktop_poll_seconds = desktop_poll_seconds
        self.session: Any | None = None
        self.script: Any | None = None
        self._detach_lock = threading.Lock()

    def _wait_for_desktop(self) -> bool:
        self.log.write("Waiting for the unlocked interactive desktop and Explorer shell.")
        while not self.stop_event.is_set():
            if interactive_desktop_ready():
                self.log.write("Interactive desktop is ready.")
                return True
            self.stop_event.wait(self.desktop_poll_seconds)
        return False

    def _on_message(self, message: dict[str, Any], data: bytes | None) -> None:
        message_type = message.get("type")
        if message_type == "log":
            self.log.write(str(message.get("payload", "")))
        elif message_type == "error":
            self.log.write(f"Frida script error: {message.get('stack') or message}")
        else:
            self.log.write(f"Frida message: {message}")

    def _send_off_reports(self) -> None:
        if self.stop_event.is_set():
            self.log.write("Shutdown is pending; skipped one-shot OFF reports.")
            return

        self.log.write("Hook is active; sending one-shot OFF reports.")
        try:
            result = subprocess.run(
                [str(self.helper_path), "off", "--no-init", "--quiet"],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
                creationflags=CREATE_NO_WINDOW,
            )
        except Exception as exc:
            self.log.write(f"One-shot OFF helper failed: {exc}")
            return

        if result.returncode == 0:
            self.log.write("One-shot OFF reports sent successfully.")
        else:
            detail = (result.stderr or result.stdout).strip()
            suffix = f": {detail}" if detail else "."
            self.log.write(
                f"One-shot OFF helper exited with code {result.returncode}{suffix}"
            )

    def _detach(self) -> None:
        with self._detach_lock:
            script, self.script = self.script, None
            session, self.session = self.session, None

            if script is not None:
                self.log.write("Unloading Frida script.")
                try:
                    script.unload()
                    self.log.write("Frida script unloaded.")
                except Exception as exc:
                    self.log.write(f"Frida script unload returned: {exc}")

            if session is not None:
                self.log.write("Detaching Frida session.")
                try:
                    session.detach()
                    self.log.write("Frida session detached.")
                except Exception as exc:
                    self.log.write(f"Frida session detach returned: {exc}")

    def run(self) -> None:
        self.log.write("Supervisor started.")
        try:
            if not self._wait_for_desktop():
                return

            # Import only after singleton ownership and desktop gating. A
            # rejected duplicate does not initialize Frida at all.
            import frida

            hook_source = self.hook_path.read_text(encoding="utf-8")
            self.log.write("Initializing the local Frida device.")
            device = frida.get_local_device()
            self.log.write("Local Frida device is ready.")

            while not self.stop_event.is_set():
                detached = threading.Event()
                try:
                    process_id = find_process_id(PROCESS_NAME)
                    if process_id is None:
                        self.stop_event.wait(self.retry_seconds)
                        continue
                    self.log.write(f"Attaching Frida to {PROCESS_NAME} PID {process_id}.")
                    session = device.attach(process_id)
                    self.session = session

                    def on_detached(*details: Any) -> None:
                        if not self.stop_event.is_set():
                            self.log.write(f"Frida session detached by target: {details}")
                        detached.set()

                    session.on("detached", on_detached)
                    script = session.create_script(hook_source)
                    self.script = script
                    script.on("message", self._on_message)
                    script.load()
                    self.log.write("Frida hook loaded.")
                    self._send_off_reports()

                    while not self.stop_event.is_set() and not detached.wait(0.25):
                        pass
                except Exception as exc:
                    if not self.stop_event.is_set():
                        self.log.write(f"Frida attach failed: {exc}")
                finally:
                    self._detach()

                if not self.stop_event.is_set():
                    self.stop_event.wait(self.retry_seconds)
        finally:
            self._detach()
            self.log.write("Supervisor stopped cleanly.")


WNDPROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t,
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class WindowHost:
    def __init__(self, supervisor: FridaSupervisor, log: Log) -> None:
        self.supervisor = supervisor
        self.log = log
        self.stop_event = supervisor.stop_event
        self.worker_done = threading.Event()
        self.hwnd: int | None = None
        self._wndproc = WNDPROC(self._window_proc)

    def _request_stop(self, reason: str) -> None:
        if not self.stop_event.is_set():
            self.log.write(f"Stop requested: {reason}.")
        self.stop_event.set()

    def _window_proc(self, hwnd: int, message: int, wparam: int, lparam: int) -> int:
        if message == WM_QUERYENDSESSION:
            self.log.write("Windows queried whether the user session may end.")
            return 1
        if message == WM_ENDSESSION:
            if wparam:
                self._request_stop("Windows confirmed the end of the user session")
                if not self.worker_done.wait(3.0):
                    self.log.write("Shutdown cleanup exceeded the three-second wait window.")
                user32.DestroyWindow(hwnd)
            else:
                self.log.write("Windows canceled the pending end of the user session.")
            return 0
        if message == WM_CLOSE:
            self._request_stop("supervisor control request")
            return 0
        if message == WM_APP_WORKER_DONE:
            user32.DestroyWindow(hwnd)
            return 0
        if message == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, message, wparam, lparam)

    def _run_worker(self) -> None:
        try:
            self.supervisor.run()
        finally:
            self.worker_done.set()
            if self.hwnd:
                user32.PostMessageW(self.hwnd, WM_APP_WORKER_DONE, 0, 0)

    def run(self) -> int:
        instance = kernel32.GetModuleHandleW(None)

        window_class = WNDCLASSW()
        window_class.lpfnWndProc = self._wndproc
        window_class.hInstance = instance
        window_class.lpszClassName = WINDOW_CLASS
        atom = user32.RegisterClassW(ctypes.byref(window_class))
        if not atom and ctypes.get_last_error() != 1410:
            raise ctypes.WinError(ctypes.get_last_error())

        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.HWND,
            wintypes.HMENU,
            wintypes.HINSTANCE,
            wintypes.LPVOID,
        ]
        user32.CreateWindowExW.restype = wintypes.HWND
        hwnd = user32.CreateWindowExW(
            0,
            WINDOW_CLASS,
            WINDOW_TITLE,
            0,
            0,
            0,
            0,
            0,
            None,
            None,
            instance,
            None,
        )
        if not hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        self.hwnd = hwnd

        worker = threading.Thread(target=self._run_worker, name="frida-supervisor")
        worker.start()

        message = wintypes.MSG()
        while (result := user32.GetMessageW(ctypes.byref(message), None, 0, 0)) > 0:
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))
        if result == -1:
            raise ctypes.WinError(ctypes.get_last_error())

        self.stop_event.set()
        # Do not let main release the named mutex while detach or a helper
        # invocation is still unwinding. Installer/removal code has its own
        # bounded wait and will fail safely instead of overlapping instances.
        worker.join()
        return 0


def find_supervisor_windows() -> list[int]:
    """Return every legacy or current supervisor control window in this session."""

    windows: list[int] = []
    previous: int | None = None
    while True:
        hwnd = user32.FindWindowExW(None, previous, None, WINDOW_TITLE)
        if not hwnd:
            return windows
        windows.append(int(hwnd))
        previous = int(hwnd)


def post_stop_to_windows(
    windows: list[int],
    post_message: Callable[[int, int, int, int], int] | None = None,
) -> None:
    if post_message is None:
        post_message = user32.PostMessageW
    failures: list[int] = []
    for hwnd in windows:
        if not post_message(hwnd, WM_CLOSE, 0, 0):
            failures.append(hwnd)
    if failures:
        handles = ", ".join(str(hwnd) for hwnd in failures)
        raise RuntimeError(f"Unable to request shutdown from window(s): {handles}")


def request_existing_supervisor_stop() -> int:
    windows = find_supervisor_windows()
    if not windows:
        return 1
    post_stop_to_windows(windows)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request-stop", action="store_true")
    parser.add_argument("--hook-path", type=Path)
    parser.add_argument("--helper-path", type=Path)
    parser.add_argument("--log-path", type=Path)
    parser.add_argument("--retry-seconds", type=float, default=5.0)
    parser.add_argument("--desktop-poll-seconds", type=float, default=2.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.request_stop:
        return request_existing_supervisor_stop()

    missing = [
        name
        for name, value in (
            ("--hook-path", args.hook_path),
            ("--helper-path", args.helper_path),
            ("--log-path", args.log_path),
        )
        if value is None
    ]
    if missing:
        raise SystemExit(f"Missing required arguments: {', '.join(missing)}")
    if args.retry_seconds <= 0 or args.desktop_poll_seconds <= 0:
        raise SystemExit("Retry intervals must be greater than zero.")

    log = Log(args.log_path)
    try:
        singleton = SupervisorMutex.try_acquire()
    except Exception as exc:
        log.write(f"Unable to acquire the supervisor singleton: {exc}")
        return 1
    if singleton is None:
        log.write(
            "Another supervisor instance already owns the singleton; "
            "exiting without Frida or HID activity."
        )
        return 0

    try:
        for label, path in (
            ("Frida hook", args.hook_path),
            ("S88 helper", args.helper_path),
        ):
            if not path.is_file():
                log.write(f"{label} was not found: {path}")
                return 1

        stop_event = threading.Event()
        supervisor = FridaSupervisor(
            args.hook_path,
            args.helper_path,
            log,
            stop_event,
            args.retry_seconds,
            args.desktop_poll_seconds,
        )
        try:
            return WindowHost(supervisor, log).run()
        except Exception as exc:
            log.write(f"Supervisor fatal error: {exc}")
            return 1
    finally:
        singleton.close()


if __name__ == "__main__":
    raise SystemExit(main())
