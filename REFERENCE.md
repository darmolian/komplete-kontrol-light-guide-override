# S88 MK2 Light Guide Reference

This document contains detailed usage and implementation information that is
not required for the recommended setup. Start with [README.md](README.md) if
you only want to install the automatic MIDI Light Guide override.

## Installed components

The installer deploys these runtime files to
`%ProgramData%\S88Mk2Lights`:

| File | Purpose |
| --- | --- |
| `s88-nihia-supervisor.exe` | Windowed task process that owns the Frida session and shutdown cleanup |
| `override_nihia_midi_lights.js` | Frida hook loaded into `NIHostIntegrationAgent` |
| `s88-lights.exe` | One-shot direct-HID helper |
| `frida-override.log` | Persistent supervisor and hook log |

The scheduled task is named
`S88 MK2 NIHostIntegrationAgent Light Override`. It runs under the installing
interactive user with highest privileges and has hard termination disabled.
Task Scheduler automatic process restart is also disabled; the supervisor's
own retry loop handles restarts of `NIHostIntegrationAgent` without creating a
second supervisor process.

The supervisor's hidden top-level window receives Windows session-end
messages. On confirmed sign-out or shutdown it stops retries and helper
launches, unloads the Frida script, detaches the Frida session, and exits. A
canceled shutdown leaves the supervisor running.

A named per-session mutex is acquired before Frida initialization or direct-HID
work. Duplicate launches exit without touching the agent or keyboard. Log lines
include the supervisor PID and a short instance ID so lifecycle records from
different processes can be distinguished. Installer, update, and removal
cleanup sends a stop request to every legacy supervisor window and verifies
that no `s88-nihia-supervisor.exe` process remains before replacing or deleting
runtime files.

## Installer options

Run the installer from elevated PowerShell:

```powershell
.\tools\install_nihia_midi_lights_task.ps1 `
  -FridaPath C:\path\to\frida.exe `
  -PythonPath C:\path\to\python.exe `
  -NoStart
```

- `-FridaPath` selects the Frida Tools installation used for the build.
- `-PythonPath` selects the Python interpreter containing PyInstaller, Frida,
  and hidapi.
- `-NoStart` registers the task without starting it immediately.

The installer stages its entry scripts under the Windows temporary directory,
builds standalone executables with PyInstaller, and removes the temporary build
tree afterward. Reinstalling first disables the existing task to prevent a
restart race, asks every running supervisor to stop through its hidden control
window, and verifies process exit before replacing files.

## Direct-HID command-line utility

The Python package and installed `s88-lights.exe` can operate without the Frida
hook. This is useful for diagnostics and experiments but is not the recommended
automatic solution.

### Install the source command

```powershell
py -m pip install .
```

### List matching interfaces

This performs enumeration without writing to the keyboard:

```powershell
s88-lights list
```

### Turn the strip off once

```powershell
s88-lights off
```

The normal sequence writes the host-mode initialization report, the OFF key
profile, and the zero per-key Light Guide frame, then closes the HID handle.

### Keep the strip off

```powershell
s88-lights off --hold
```

Hold mode refreshes the profile and Light Guide until Ctrl+C. Its default
interval is 250 milliseconds:

```powershell
s88-lights off --hold --interval 0.5
```

### Other options

```text
--no-init          Skip the host-mode initialization report.
--interface INDEX  Open a specific interface from `s88-lights list`.
--quiet            Suppress normal command output.
```

If the console command is unavailable, invoke the package directly:

```powershell
py -m s88lights off --hold
```

The installed standalone helper can be run directly:

```powershell
& "$env:ProgramData\S88Mk2Lights\s88-lights.exe" off --no-init
```

## HID protocol

The S88 MK2 is a composite USB device. Its Light Guide uses vendor-specific
HID output reports rather than ordinary MIDI or SysEx.

| Item | Value |
| --- | --- |
| Native Instruments vendor ID | `0x17cc` |
| S88 MK2 product ID | `0x1630` |
| Host-mode report | `0xA0` |
| MIDI key-profile report | `0xA4` |
| Per-key Light Guide report | `0x81` |
| OFF palette value | `0x00` |

The Frida hook intercepts `WriteFile` inside `NIHostIntegrationAgent`. For an
`0xA4` profile, it replaces the key-up and key-down palette fields with
`0x00`. It does not modify `0x81`, so NKS/instrument lighting remains available.

The direct-HID helper constructs a 129-byte `0xA4` profile and a 250-byte
`0x81` frame consisting of the report ID plus 249 zero bytes. Both writes are
volatile. Power-cycling the keyboard or a newer host report can replace them.

The `0xA0 0x00 0x00` initialization sequence is used by existing MK2
integrations, but Native Instruments has not publicly documented its meaning.
The automatic supervisor deliberately runs its one-shot helper with
`--no-init`.

## Why the NI template file cannot store OFF

Native Instruments stores MK2 MIDI templates in a JSON file, but its `Color`
property is an index into the editor's accepted colors. Observed values include
`0` for blue/default, `1` for red, and `2` for orange. Invalid values are
normalized to the default.

The raw HID protocol uses the separate palette value `0x00` for OFF, but the
settings schema has no accepted OFF index. `NIHostIntegrationAgent` validates
the file before creating its HID report, so editing the JSON cannot persist
the raw OFF value.

## Legacy direct-HID startup

Before the Frida supervisor existed, the direct-HID utility could be placed in
the user's Startup folder in hold mode. This method continually competes with
Native Instruments software and is retained only for reference.

Press Win+R, open `shell:startup`, and create a shortcut similar to:

```text
C:\Windows\pyw.exe -m s88lights off --hold --quiet
```

Using `pyw.exe` avoids a visible console. Prefer the scheduled Frida supervisor
described in the README.

## Detailed troubleshooting

### No S88 MK2 found

- Verify that the keyboard is the S88 MK2.
- Power-cycle it and try a direct motherboard USB port.
- Run `s88-lights list` and inspect the detected interfaces.

### HID access denied or unable to open

Close Komplete Kontrol and the DAW for the first direct-HID test. Another
application may hold the selected interface exclusively.

### Lights return

HID reports describe volatile state. An NI host, DAW, or other lighting tool
can apply a newer profile. The automatic supervisor reattaches after the NI
agent restarts; standalone CLI testing can use `--hold`.

### Strip stays off only until a key is pressed

The key-down color in the active `0xA4` profile was probably restored. Retry
without `--no-init` during standalone testing and check for another program
writing a newer profile.

### Display or controls behave unexpectedly

Stop the standalone utility and power-cycle the keyboard. The project does not
write firmware, but its volatile key profile may replace custom MIDI colors.

### Restart or shutdown problems

Inspect the end of:

```powershell
Get-Content "$env:ProgramData\S88Mk2Lights\frida-override.log" -Tail 50
```

A normal shutdown records script unload, session detach, and clean supervisor
exit. If those entries are absent, disable the task while investigating:

```powershell
Disable-ScheduledTask `
  -TaskName "S88 MK2 NIHostIntegrationAgent Light Override"
```

## Implementation sources

The protocol implementation is based on the MIT-licensed
[SynthesiaKontrol](https://github.com/ojacques/SynthesiaKontrol), which includes
S88 MK2 support, and was cross-checked against
[KompleteColorController](https://github.com/AMoir117/KompleteColorController).
The latter independently documents USB HID, MK2 report `0xA4`, and OFF color
code `0x00`.

For the capture history and deeper analysis, see
[REVERSE_ENGINEERING.md](REVERSE_ENGINEERING.md).
