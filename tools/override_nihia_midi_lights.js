/*
 * Prevent NIHostIntegrationAgent from restoring the S-Series MK2 MIDI-mode
 * Light Guide color.
 *
 * The agent writes MIDI profile report 0xA4 through WriteFile. That report
 * contains sixteen 8-byte zone records; bytes 4 and 5 within each record are
 * the key-up and key-down palette values. Zero is the hardware OFF value.
 *
 * This hook intentionally leaves report 0x81 alone. That report carries
 * direct per-key lighting used by NKS/instrument integration.
 *
 * Run from an elevated Windows PowerShell:
 *   frida -n NIHostIntegrationAgent.exe \
 *     -l .\tools\override_nihia_midi_lights.js
 */

"use strict";

const MIDI_PROFILE_REPORT_ID = 0xa4;
const MIDI_PROFILE_LENGTH = 129;
const ZONE_COUNT = 16;
const ZONE_SIZE = 8;
const FIRST_ZONE_OFFSET = 1;
const KEY_UP_COLOR_OFFSET = 4;
const KEY_DOWN_COLOR_OFFSET = 5;

function attachWriteFileOverride() {
    const address = Module.getGlobalExportByName("WriteFile");

    Interceptor.attach(address, {
        onEnter(args) {
            const buffer = args[1];
            const length = args[2].toUInt32();

            if (
                buffer.isNull() ||
                length < MIDI_PROFILE_LENGTH ||
                buffer.readU8() !== MIDI_PROFILE_REPORT_ID
            ) {
                return;
            }

            let changed = false;

            for (let zone = 0; zone < ZONE_COUNT; zone++) {
                const record = FIRST_ZONE_OFFSET + zone * ZONE_SIZE;
                const keyUp = buffer.add(record + KEY_UP_COLOR_OFFSET);
                const keyDown = buffer.add(record + KEY_DOWN_COLOR_OFFSET);

                if (keyUp.readU8() !== 0 || keyDown.readU8() !== 0) {
                    changed = true;
                }

                keyUp.writeU8(0);
                keyDown.writeU8(0);
            }

            if (changed) {
                console.log(
                    "[A4] Replaced MIDI key-up/key-down colors with OFF"
                );
            }
        },
    });

    console.log(`[+] Hooked WriteFile at ${address}`);
}

console.log(
    `[+] Attached to ${Process.mainModule.name} pid=${Process.id} (${Process.arch})`
);
attachWriteFileOverride();
console.log("[+] MIDI-mode Light Guide override active; NKS report 0x81 is unchanged.");
