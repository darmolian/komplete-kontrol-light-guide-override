"""Command-line interface for the S88 MK2 light-guide utility."""

from __future__ import annotations

import argparse
import sys
import time

from .device import S88, S88Error, describe_interfaces, enumerate_s88


def _positive_interval(value: str) -> float:
    interval = float(value)
    if interval < 0.05:
        raise argparse.ArgumentTypeError("interval must be at least 0.05 seconds")
    return interval


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="s88-lights",
        description="Turn off the Komplete Kontrol S88 MK2 key light strip.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    off = subparsers.add_parser("off", help="send an all-off light-guide frame")
    off.add_argument(
        "--hold",
        action="store_true",
        help="keep sending the off frame until Ctrl+C",
    )
    off.add_argument(
        "--interval",
        type=_positive_interval,
        default=0.25,
        metavar="SECONDS",
        help="hold-mode refresh interval (default: 0.25)",
    )
    off.add_argument(
        "--no-init",
        action="store_true",
        help="skip the MK2 host-mode initialization report",
    )
    off.add_argument(
        "--interface",
        type=int,
        metavar="INDEX",
        help="use a specific interface index shown by the list command",
    )
    off.add_argument("--quiet", action="store_true", help="suppress normal output")

    subparsers.add_parser("list", help="list matching S88 MK2 HID interfaces")

    return parser


def _list_devices() -> int:
    interfaces = enumerate_s88()
    if not interfaces:
        print("No S88 MK2 found (USB VID:PID 17cc:1630).")
        return 1
    print("\n".join(describe_interfaces(interfaces)))
    return 0


def _turn_off(args: argparse.Namespace) -> int:
    with S88(path_index=args.interface) as keyboard:
        if not args.no_init:
            keyboard.initialize_host_mode()
        keyboard.apply_off_profile()
        keyboard.lights_off()

        if not args.quiet:
            if args.hold:
                print("Light Guide is off; holding it off. Press Ctrl+C to stop.")
            else:
                print("Light Guide off frame sent.")

        if args.hold:
            while True:
                time.sleep(args.interval)
                keyboard.apply_off_profile()
                keyboard.lights_off()
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "list":
            return _list_devices()
        return _turn_off(args)
    except KeyboardInterrupt:
        if not getattr(args, "quiet", False):
            print("\nStopped. The last all-off frame remains active.")
        return 0
    except S88Error as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
