# Komplete Kontrol Light Guide Override

This project keeps the MIDI-mode Light Guide off on a Native Instruments
Komplete Kontrol S88 MK2 connected to Windows. It removes the otherwise
persistent key-strip color while preserving NKS/instrument per-key lighting in
Komplete Kontrol and compatible DAWs.

It is intended for S88 MK2 owners who:

- use the Native Instruments Windows driver and `NIHostIntegrationAgent`;
- want the Light Guide dark in MIDI mode; and
- still want instrument-specific NKS lighting when it is available.

This is an unofficial utility. It targets the S88 MK2 (`USB 17cc:1630`), not
the MK1, MK3, S49, or S61. It changes volatile lighting state only and does not
write firmware.

## Why this project exists

Sending an OFF command directly to the keyboard works only until something
writes a newer lighting profile. The keyboard's lighting state is volatile,
and Native Instruments software can restore the MIDI-mode color after a
template change, instrument or DAW transition, keyboard reconnect, or restart
of `NIHostIntegrationAgent`. A utility that sends the command once therefore
cannot provide a persistent override, while one that continuously resends it
competes with Native Instruments for control of the device.

This project enforces OFF at the source instead: it changes only the MIDI-mode
color fields in each relevant report produced by `NIHostIntegrationAgent` and
allows its other lighting traffic to pass through. A supervisor restores the
override after agent restarts and across Windows sign-ins and reboots. It waits
for the interactive desktop before touching the agent or keyboard, and it
unloads and detaches cleanly during sign-out, restart, and shutdown. This makes
the behavior persistent without suppressing NKS/instrument Light Guide data or
running HID writes continuously.

## How it works

Native Instruments restores the MIDI-mode color through a vendor-specific HID
report sent by `NIHostIntegrationAgent`. The accepted Native Instruments
template settings do not provide an OFF color, so this project changes the
report immediately before it reaches the keyboard.

```text
Windows Task Scheduler
        |
        v
Windowed supervisor
        |-- waits for the unlocked Explorer desktop
        |-- attaches Frida to NIHostIntegrationAgent
        |       |
        |       `-- changes MIDI profile colors to OFF
        |
        `-- runs a one-shot direct-HID helper
                |
                `-- clears the currently displayed Light Guide
```

The Frida hook modifies the key-up and key-down colors in MIDI profile report
`0xA4`. It leaves report `0x81`, used for NKS/instrument per-key lighting,
unchanged.

The scheduled supervisor runs only after the user's real desktop is unlocked;
it does not touch Frida or the keyboard during Automatic Restart Sign-On,
the lock screen, or other pre-desktop startup processing. If the NI agent
restarts, the supervisor reattaches and reapplies the one-shot OFF state.

Before any Frida or HID work, the supervisor acquires a named Windows mutex.
An accidental second launch records its own process and instance ID, then exits
without attaching another hook or opening the keyboard. The scheduled task
does not automatically restart a failed supervisor; this avoids restart races,
while the running supervisor still handles NI agent restarts itself.

During sign-out, restart, or shutdown, the supervisor receives Windows
session-end notification, stops new work, unloads the Frida script, explicitly
detaches the Frida session, and exits. Task Scheduler hard termination is
disabled so this cleanup path is used.

## Setup

### Requirements

- Windows with the Native Instruments S88 MK2 driver and software installed
- Python 3.10 or newer
- The S88 MK2 connected and powered on

### 1. Install Python and the build dependencies

If Python is not already installed, download the official
[Python install manager for Windows](https://www.python.org/downloads/windows/).
The Microsoft Store version linked by Python.org is the recommended choice for
most Windows users. Install the normal 64-bit release; this project does not
require a free-threaded, debug, ARM, or source build.

After installing the manager, close and reopen PowerShell so Windows refreshes
its command aliases. Install a supported Python runtime and verify it:

```powershell
py install 3.14
py --version
py -m pip --version
```

Any regular Python version from 3.10 onward is supported. If you use the older
standalone Python installer instead of the install manager, enable
**Add python.exe to PATH** and install the Python launcher so the `py` command
is available.

If PowerShell says that `py` is not recognized, open **Manage app execution
aliases** from the Windows Start menu and enable the Python install manager and
Python default aliases. Then open a new PowerShell window and retry the
verification commands.

With Python working, open PowerShell in this repository and install the build
dependencies:

```powershell
py -m pip install frida-tools ".[build]"
```

Python, Frida, PyInstaller, and hidapi are needed to build the two standalone
runtime executables. They are not needed after installation.

### 2. Install the scheduled task

Open PowerShell with **Run as administrator**, return to this repository, and
run:

```powershell
.\tools\install_nihia_midi_lights_task.ps1
```

The installer:

- builds the windowed Frida supervisor and direct-HID helper;
- copies the executables and hook to `%ProgramData%\S88Mk2Lights`;
- registers an elevated task named
  `S88 MK2 NIHostIntegrationAgent Light Override`; and
- starts the task immediately.

The installed task uses only the copies under `%ProgramData%`. Moving or
deleting this repository afterward does not break the installation.

If Frida or Python cannot be found automatically, provide their paths:

```powershell
.\tools\install_nihia_midi_lights_task.ps1 `
  -FridaPath "C:\path\to\frida.exe" `
  -PythonPath "C:\path\to\python.exe"
```

### 3. Verify operation

From elevated PowerShell:

```powershell
Get-ScheduledTask -TaskName "S88 MK2 NIHostIntegrationAgent Light Override"
Get-Content "$env:ProgramData\S88Mk2Lights\frida-override.log" -Tail 30
```

A successful start includes messages similar to:

```text
Interactive desktop is ready.
Frida hook loaded.
One-shot OFF reports sent successfully.
```

A clean restart or sign-out records:

```text
Unloading Frida script.
Frida script unloaded.
Detaching Frida session.
Frida session detached.
Supervisor stopped cleanly.
```

### Temporarily stop the override

To stop the override for the rest of the current Windows session, open an
elevated PowerShell and run:

```powershell
Start-Process `
  "$env:ProgramData\S88Mk2Lights\s88-nihia-supervisor.exe" `
  -ArgumentList "--request-stop" `
  -Verb RunAs `
  -Wait
```

This uses the supervisor's clean shutdown path: it unloads the Frida script,
detaches every matching session, and exits. The task remains enabled but does
not automatically restart the supervisor, so it stays stopped until the next
Windows logon or a manual start. Avoid Task Scheduler's **End** command and
direct process termination because they can bypass cleanup.

To start it again during the current session:

```powershell
Start-ScheduledTask `
  -TaskName "S88 MK2 NIHostIntegrationAgent Light Override"
```

Use the log command from the verification step to confirm that a stop ended
with `Supervisor stopped cleanly.`

## Updating

Run the installer again from elevated PowerShell. It asks the installed
supervisor to detach cleanly, rebuilds and replaces the runtime files, and
restarts the task.

## Removing

From elevated PowerShell:

```powershell
.\tools\remove_nihia_midi_lights_task.ps1
```

Removal gracefully stops the supervisor, unregisters the task, and removes the
installed executables and hook. The runtime log is retained.

## Troubleshooting

- **The task does not start:** run the status and log commands above from an
  elevated PowerShell window.
- **The hook cannot attach:** confirm `NIHostIntegrationAgent.exe` is running
  and that the Native Instruments software recognizes the keyboard.
- **The one-shot helper fails:** power-cycle the keyboard and try a direct USB
  port. Close other software that may have exclusive access for the first test.
- **The lights return:** inspect the log for an NI agent restart or another
  application applying a newer light profile.
- **A restart or shutdown is abnormal:** disable the scheduled task and inspect
  the final log entries. A normal shutdown must contain the unload, detach, and
  clean-stop messages shown above.

## More information

- [REFERENCE.md](REFERENCE.md) documents the direct-HID CLI, installer options,
  runtime files, HID reports, legacy usage, and detailed troubleshooting.
- [REVERSE_ENGINEERING.md](REVERSE_ENGINEERING.md) contains the investigation,
  captured report sequence, and notes about `NIHostIntegrationAgent`.

The project is MIT licensed and is not affiliated with Native Instruments.
