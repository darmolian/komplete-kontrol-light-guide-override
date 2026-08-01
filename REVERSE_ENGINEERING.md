# NIHostIntegrationAgent communication notes

## Installed Windows architecture

Static inspection of `NIHostIntegrationAgent.exe` shows imports from:

- `HID.DLL`: device enumeration, HID capabilities, feature reports, and input
  reports.
- `KERNEL32.DLL`: `CreateFileW`, `ReadFile`, `WriteFile`, and
  `DeviceIoControl`.
- `SETUPAPI.DLL`: HID device-interface enumeration.
- `KERNEL32.DLL` named-pipe functions: `CreateNamedPipeW`,
  `ConnectNamedPipe`, `CallNamedPipeW`, and related calls.

The binary contains device definitions for the Komplete Kontrol S49/S61/S88
MK2 and a `MidiMappingClient` implementation. This is consistent with the
agent acting as both the IPC server and the owner of the hardware connection:

```text
DAW / Komplete Kontrol
        |
        | NI private IPC over Windows named pipes
        v
NIHostIntegrationAgent.exe
        |
        | Windows HID / USB output reports
        v
Komplete Kontrol S88 MK2
```

## Reverse-engineered IPC

The public Rebellion project identifies the Windows bootstrap pipe as:

```text
\\.\pipe\com.native-instruments.NIHostIntegrationAgent
```

A client connects with the MK2 family identifier `0x1610` and the keyboard
serial number. The bootstrap reply supplies per-device request and notification
pipe names. Rebellion identifies the LED IPC message ID as `0x036c7500`; its
payload is an array of palette/intensity bytes. The agent translates that
higher-level IPC message into hardware reports.

This means that an additional client can send LED data *through* the agent.
It does not automatically make that client a man-in-the-middle and cannot
passively read or suppress another client's already-connected named-pipe
traffic.

## Capture the agent's HID writes

The least invasive high-signal experiment is dynamic instrumentation of the
agent's Windows device calls. Frida temporarily instruments the running
process, but the included script is capture-only: it does not modify report
buffers, function arguments, or return values.

From an elevated regular Windows PowerShell in this project:

```powershell
py -m pip install frida-tools
frida -n NIHostIntegrationAgent.exe -l .\tools\trace_nihia_hid.js
```

If attaching by name fails, find the PID and attach to it:

```powershell
Get-Process NIHostIntegrationAgent
frida -p <PID> -l .\tools\trace_nihia_hid.js
```

With the trace active:

1. Leave the S88 in the affected MIDI template.
2. Select an instrument/track that causes the red flash.
3. Change the MIDI-template color in Komplete Kontrol if useful.
4. Copy the report headings and hex dumps from the Frida console.

The probe watches `WriteFile`, `HidD_SetFeature`, and `DeviceIoControl`, but
filters out normal named-pipe traffic. Expected candidates include:

- `0xA4`, 129 bytes: sixteen MIDI key-zone records. Each record contains two
  palette bytes for key-up and key-down color.
- `0x81`, commonly 250 bytes: the direct per-key Light Guide map.

Do not restart `NIHostIntegrationAgent` while Frida is attached; restarting
terminates the instrumented process. Restart it first, then attach to the new
process.

## USB-level fallback

If process instrumentation is blocked, USBPcap and Wireshark can passively
capture the same traffic below the HID API. Capture the root hub containing
USB VID:PID `17cc:1630`, then trigger one action at a time:

1. Agent restart.
2. MIDI template selection.
3. DAW instrument selection.
4. One execution of `s88-lights off`.

Comparing those captures should identify which exact report restores red.
USBPcap is passive; it cannot alter the traffic.

## Interception choices

From least to most invasive:

1. **Frida user-mode rewrite:** after a capture confirms the report, modify
   only its Light Guide bytes in the agent immediately before `WriteFile`.
   This preserves the agent and other integration features, but the hook must
   be reattached whenever the agent restarts.
2. **NI IPC client:** connect as another Komplete Kontrol client and send OFF
   through the agent. This avoids direct USB access but does not inherently
   suppress competing clients.
3. **Named-pipe proxy:** place a proxy between NI clients and the agent. This
   requires controlling pipe creation order and implementing enough of NI's
   private protocol; it is substantially more work and fragile across updates.
4. **Windows HID filter driver:** intercept output reports in the kernel. This
   is the most reliable transparent filter, but requires driver development,
   administrator installation, and signing. It is excessive for this use case.
5. **Patch the NI executable:** not recommended. Updates replace it, signature
   checks and security products may object, and an error can break all hardware
   integration.

The recommended next step is capture-only Frida instrumentation. A rewrite
should be implemented only after confirming the exact report, length, and
bytes produced by the installed NI version.

## Observed MIDI-mode instrument change

An S88 MK2 trace from the installed Windows agent showed this relevant
sequence during a MIDI-mode instrument change:

```text
0xA0
0x80
0xA4  a4 7f 00 00 33 04 06 ...
0x81  81 00 00 00 00 00 00 ...
0x80
0x81  81 00 00 00 00 00 00 ...
```

The agent uses a fixed 204-byte `WriteFile` call in this path, although only
the defined portion of each report is meaningful. The direct Light Guide
reports (`0x81`) were already zero. The profile report (`0xA4`) restored
nonzero key-up and key-down palette values (`0x04` and `0x06`) in its active
zone. This identifies `0xA4`, rather than `0x81`, as the source of the
MIDI-mode red strip in this transition.

The experimental override zeros the two palette fields in all sixteen `0xA4`
zone records immediately before the agent calls `WriteFile`:

```powershell
frida -n NIHostIntegrationAgent.exe `
  -l .\tools\override_nihia_midi_lights.js
```

It does not modify `0x81`, so direct per-key/NKS lighting remains available.

## Sources

- [Rebellion](https://github.com/terminar/rebellion)
- [qKontrol](https://github.com/GoaSkin/qKontrol)
- [SynthesiaKontrol](https://github.com/ojacques/SynthesiaKontrol)
- [Frida JavaScript API](https://frida.re/docs/javascript-api/)
- [USBPcap](https://desowin.org/usbpcap/)
