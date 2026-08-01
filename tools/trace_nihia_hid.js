/*
 * Capture likely Native Instruments HID output reports in
 * NIHostIntegrationAgent.exe.
 *
 * This script is intentionally read-only: it logs buffers but never modifies
 * them or changes function return values.
 *
 * Run from an elevated Windows PowerShell:
 *   frida -n NIHostIntegrationAgent.exe -l .\tools\trace_nihia_hid.js
 */

"use strict";

const MAX_REPORT_LENGTH = 1024;
const FULL_DUMP_IDS = new Set([
    0x80, 0x81, 0x82,
    0xa0, 0xa1, 0xa2, 0xa3, 0xa4, 0xa5,
]);

function callerDescription(address) {
    try {
        const module = Process.findModuleByAddress(address);
        const symbol = DebugSymbol.fromAddress(address);
        if (module !== null) {
            return `${module.name}!${symbol.name || address}`;
        }
        return symbol.toString();
    } catch (_) {
        return address.toString();
    }
}

function inspectBuffer(api, handle, buffer, length, returnAddress, extra) {
    if (buffer.isNull() || length <= 0 || length > MAX_REPORT_LENGTH) {
        return;
    }

    try {
        const reportId = buffer.readU8();

        // NI IPC messages are little-endian and usually begin with 0x00 or an
        // ASCII byte. HID output report IDs observed on the MK2 begin at 0x80.
        // Restricting the trace keeps named-pipe WriteFile traffic quiet.
        if (reportId < 0x80) {
            return;
        }

        const known = FULL_DUMP_IDS.has(reportId);
        const dumpLength = known ? length : Math.min(length, 64);
        const suffix = extra ? ` ${extra}` : "";

        console.log(
            `\n[${api}] handle=${handle} id=0x${reportId
                .toString(16)
                .padStart(2, "0")} length=${length}${suffix}`
        );
        console.log(`caller=${callerDescription(returnAddress)}`);
        console.log(
            hexdump(buffer, {
                offset: 0,
                length: dumpLength,
                header: true,
                ansi: false,
            })
        );
        if (!known && dumpLength !== length) {
            console.log(`(unknown report: showing first ${dumpLength} bytes)`);
        }
    } catch (error) {
        console.log(`[${api}] unable to inspect buffer: ${error}`);
    }
}

function attachWriteFile() {
    const address = Module.getGlobalExportByName("WriteFile");
    Interceptor.attach(address, {
        onEnter(args) {
            const length = args[2].toUInt32();
            inspectBuffer(
                "WriteFile",
                args[0],
                args[1],
                length,
                this.returnAddress,
                ""
            );
        },
    });
    console.log(`[+] Hooked WriteFile at ${address}`);
}

function attachHidSetFeature() {
    const hid = Process.findModuleByName("HID.DLL");
    if (hid === null) {
        console.log("[-] HID.DLL is not loaded; skipping HidD_SetFeature");
        return;
    }

    const address = hid.findExportByName("HidD_SetFeature");
    if (address === null) {
        console.log("[-] HidD_SetFeature export not found");
        return;
    }

    Interceptor.attach(address, {
        onEnter(args) {
            const length = args[2].toUInt32();
            inspectBuffer(
                "HidD_SetFeature",
                args[0],
                args[1],
                length,
                this.returnAddress,
                ""
            );
        },
    });
    console.log(`[+] Hooked HidD_SetFeature at ${address}`);
}

function attachDeviceIoControl() {
    const address = Module.getGlobalExportByName("DeviceIoControl");
    Interceptor.attach(address, {
        onEnter(args) {
            const controlCode = args[1].toUInt32();
            const inputLength = args[3].toUInt32();
            inspectBuffer(
                "DeviceIoControl",
                args[0],
                args[2],
                inputLength,
                this.returnAddress,
                `ioctl=0x${controlCode.toString(16)}`
            );
        },
    });
    console.log(`[+] Hooked DeviceIoControl at ${address}`);
}

console.log(
    `[+] Attached to ${Process.mainModule.name} pid=${Process.id} (${Process.arch})`
);
attachWriteFile();
attachHidSetFeature();
attachDeviceIoControl();
console.log("[+] Read-only HID trace active. Trigger a MIDI-mode instrument change.");
