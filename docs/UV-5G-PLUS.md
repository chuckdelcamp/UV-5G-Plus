# Kestrel on the Baofeng UV-5G Plus (experimental, receive only)

The UV-5G Plus and its twin, the GM-5RH, use the UV-5RM's board and processor with a different RF chip: the
**AT1846S** instead of the BK4829. The normal `release/firmware.BF` and the web flasher **do not fit it**. This
build does the same job with an AT1846S driver.

> **Status: never run on a UV-5G Plus.** It passes an emulator test (`tools/test_at1846s.py`), which checks
> register writes, not radio performance. The driver it's based on has been run on one GM-5RH, receiving only.
>
> **Flashing can't be undone.** Nobody has a copy of the factory GMRS firmware (V1.05). See [Going back](#going-back).

## Check the radio

Turn it off, then hold **8** while turning it on.

| First line | What to do |
|---|---|
| `5RHL` (expected: `5RHL`, `1.05`, `GMRS`) | Right hardware |
| `5RHNRF…`, `5RHBK` or anything else | **Stop.** It has another RF chip, and this build doesn't fit |

## What works

| | |
|---|---|
| Expected to work | FM receive 136–174, 220–260 and 400–520 MHz, wide and narrow; squelch; scanning; FM broadcast; CTCSS / DCS and DTMF receive (unproven on air) |
| Not possible on this chip | AM (so no airband), USB, 6.25 kHz mode, voice scrambler, tone search (`#` `8`), tail tone detection. Menus may still offer them; they do nothing useful |
| Locked out | **Transmit.** The code that switches the transmitter on is left out of this build, whatever "No TX" says |

The [GMRS app](MANUAL.md#gmrs) shows the 22 GMRS channels on one screen, receive only.

**Don't install these apps.** They drive the other RF chip directly: `5-range-check`, `9-freq-copy`,
`14-messages`, `17-cw-trainer`, `18-tone-call`. The rest open in the emulator.

## Install

Python 3, `pip install pyserial`, a two-pin Baofeng cable and a full battery. `PORT` is as in
[INSTALL.md](INSTALL.md#what-you-need). Stop at the first step that doesn't go as described.

1. **Back up**, with the radio on its main screen. Note the `gmrs` at the end:

   ```
   python3 tools/radio_read.py PORT my-backup/uv5gplus.img gmrs
   ```

   It should print `5RH     +L00000`; the **L** is the AT1846S board. It only reads. It saves the channels and, in
   `uv5gplus.img.cal`, the factory calibration. Keep both somewhere safe.
2. **Enter flash mode:** radio off, hold both small side buttons (not PTT), turn it on. The screen stays black. Then:

   ```
   python3 tools/bootloader_probe.py PORT
   ```

   Go on only if it says `BOOTLOADER ANSWERED`. Up to here nothing has been changed.
3. **Flash.** This is the step with no way back:

   ```
   python3 tools/flash_bf.py release/uv-5g-plus/firmware-rx-only.BF PORT eb21fbcbe9c16a62
   ```
4. **Settings app**, with the radio on its main screen, then the others if all is well:

   ```
   python3 tools/cps_tool.py PORT app 0 release/apps/0-settings.app
   python3 tools/cps_tool.py PORT app 1 release/apps/1-channels.app 2 release/apps/2-locator.app 3 release/apps/3-spectrum.app 4 release/apps/4-band-sweep.app 5 release/apps/6-satellite.app 6 release/apps/7-scanner.app 7 release/apps/8-fm-radio.app 8 release/apps/10-fox-hunt.app 9 release/apps/11-repeater-finder.app 10 release/apps/12-band-scan.app 11 release/apps/13-activity-log.app 12 release/apps/15-signal-chart.app 13 release/apps/16-pmr446.app 14 release/apps/19-calculator.app 15 release/apps/20-radio-calc.app 16 release/apps/21-timer.app 17 release/apps/22-radio-guide.app 18 release/apps/23-snake.app 19 release/apps/24-gmrs.app
   ```

**First checks:** a NOAA weather channel (162.400–162.550 MHz) is heard clearly, the squelch closes on an empty
channel, and the S-meter moves.

## Going back

- **Bad or interrupted flash:** the bootloader isn't touched. Enter flash mode again and repeat step 3.
- **Back to Baofeng firmware:** not to GMRS V1.05. Baofeng's UV-5RH "L" image,
  [`5RH_AT1846S_V0.07`](https://github.com/amoxu/Baofeng-UV-5RM-5RH-RE/tree/main/factory_firmware/L_AT1846S), has been
  [reported to work on a UV-5G Plus](https://github.com/amoxu/Baofeng-UV-5RM-5RH-RE/issues/8), flashed with
  Baofeng's Windows tool. It makes the radio a UV-5RH, which isn't limited to GMRS. Nobody has reported
  going from Kestrel to it.

## Transmitting

With any modified firmware the radio is no longer certified for GMRS (FCC Part 95E), so transmitting on GMRS or
FRS with it isn't allowed, even with a GMRS licence. If you need it for GMRS, leave it on factory firmware.

For licensed amateurs there is a build option, `--features at1846s-tx`, limited to 136–174, 220–260 and
400–520 MHz on top of Kestrel's own band lock. **It has never been on the air**: power, deviation, tones
and spurious output are unknown. Use a dummy load and check it with a spectrum analyser or SDR first.

## Build and test

```
cd firmware
cargo build --release --features at1846s
python3 ../tools/elf2bin.py target/thumbv7em-none-eabi/release/bf5rh-fw image.bin
python3 ../tools/wrap.py image.bin firmware-rx-only.BF
cd ..
python3 tools/test_at1846s.py firmware/image.bin release/apps     # needs: pip install unicorn
```

Without the feature the build is the same as before, byte for byte.

## Where this comes from

- The driver, `firmware/src/drivers/at1846s.rs`, is from
  [gm5rh-at1846s-firmware](https://github.com/Donbow2007/gm5rh-at1846s-firmware) (GPL-3.0) by Donbow2007. Changed
  here: Kestrel's interface, the transmit lock, signal scaling and DTMF receive.
- The driver's power-up, receive, transmit and bandwidth tables (85 entries) and CTCSS thresholds were compared with
  Baofeng's `5RH_AT1846S_V0.07` image and are identical. The DTMF receive settings aren't from there and are the least certain.
- Why the hardware should match: that project found the GM-5RH certified under `2AJGM-5GPLUS`, the UV-5G Plus's FCC ID;
  CHIRP uses one driver for both; and the AT1846S image above ran on a UV-5G Plus. No one has published photos of the
  inside of a UV-5G Plus.
