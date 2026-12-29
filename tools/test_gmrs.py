"""Runs the GMRS app in the emulator, on either radio type: channels, repeater
inputs, bandwidth, scan, tone squelch, saving, and that it never transmits.

  python3 tools/test_gmrs.py image.bin gmrs.app [--at1846s] [--shots DIR]
"""
import argparse
import os

import rf_models
import screen_emu as emu
import test_at1846s as t5g

# 47 CFR 95.1763, typed out rather than calculated as the app does.
MHZ = [462.5625, 462.5875, 462.6125, 462.6375, 462.6625, 462.6875, 462.7125,
       467.5625, 467.5875, 467.6125, 467.6375, 467.6625, 467.6875, 467.7125,
       462.5500, 462.5750, 462.6000, 462.6250, 462.6500, 462.6750, 462.7000, 462.7250]
INPUT = {15: 467.5500, 16: 467.5750, 17: 467.6000, 18: 467.6250,
         19: 467.6500, 20: 467.6750, 21: 467.7000, 22: 467.7250}


class Fd(emu.Rf):
    """The UV-5RM's chip: notes TX (REG_30's PA bias or PA
    driver bit; a key beep, 0x0302, has neither); measures an 88.5 Hz tone."""

    def __init__(self):
        super().__init__()
        self.keyed = []

    def read(self, a):
        if a == 0x69:                            # no DCS
            return 0x8000
        if a == 0x68:                            # 88.5 Hz reads 1803
            return 1803 if self.signals else 0x8000
        return super().read(a)

    def sck_rise(self, sda):
        before = self.phase
        super().sck_rise(sda)
        if before == "w" and self.phase == "done" and self.addr == 0x30 and self.regs[0x30] & 0x4008:
            self.keyed.append(f"{self.regs[0x30]:#06x}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image"); ap.add_argument("app")
    ap.add_argument("--at1846s", action="store_true")
    ap.add_argument("--shots")
    a = ap.parse_args()
    new_rf = t5g.At1846s if a.at1846s else Fd
    tag = "5g" if a.at1846s else "5rm"
    passed = []

    def ok(cond, what):
        assert cond, what
        passed.append(what)
        print("ok  ", what, flush=True)

    def shot(name):
        if a.shots:
            r.save_png(os.path.join(a.shots, f"gmrs-{tag}-{name}.png"))

    def start(nor):
        r = emu.Radio(a.image, nor=nor)
        r.rf = new_rf()
        r.run_ms(2500)
        r.press("MENU"); r.press("MENU", after_ms=1200)
        return r

    mhz = lambda: r.rf.freq_hz() / 1e6
    near = lambda x: abs(mhz() - x) < 0.0002
    wide = lambda: (r.rf.pages[(0, 0x30)] & 0x3000 == 0x3000) if a.at1846s else r.rf.regs[0x43] == 0x3028
    speaker = lambda: r.odt["B"] >> 7 & 1

    nor = bytearray(b"\xff" * emu.NOR_SIZE)
    nor[0:32] = t5g.channel(146_520_000, 146_520_000, "TEST 2M")
    nor[0xF000:0xF0C0] = b"\x20" * 0xC0          # not blank, or the defaults are used
    nor[0xF0C0:0xF0CA] = bytes([0, 16, 18, 20, 22, 24, 26, 28, 30, 32]) if a.at1846s else \
        bytes([0, 89, 91, 93, 95, 97, 99, 102, 105, 107])
    nor[0xF0D0:0xF0DA] = bytes(max(0, x - 2) for x in nor[0xF0C0:0xF0CA])
    nor[0xF0E0:0xF120] = bytes(0x40)
    b = emu.slot_addr(0)
    d = open(a.app, "rb").read()
    nor[b:b + len(d)] = d

    # The user's TX lock off all through, so the app itself has to refuse. A
    # setting is changed first, to have a saved record.
    r = emu.Radio(a.image, nor=bytes(nor))
    r.rf = new_rf()
    r.run_ms(2500)
    r.hold("6"); r.press("UP"); r.press("MENU", after_ms=3000)
    nor = r.nor.mem
    rf_models.patch_settings(nor, lambda p: p.__setitem__(3, 0))
    r = emu.Radio(a.image, nor=bytes(nor))
    r.rf = new_rf()
    r.run_ms(2500)
    r.press("PTT", ms=600)
    if a.at1846s:
        ok(not r.rf.keyed, "main screen: PTT does nothing on the receive-only build")
    else:
        ok(r.rf.keyed, "control: PTT on the main screen does transmit")

    r = start(bytes(nor))
    ok(near(MHZ[0]), "opens on channel 1")
    shot("open")
    got = []
    for ch in range(1, 23):
        got.append((near(MHZ[ch - 1]), wide() == (ch >= 15)))
        r.press("UP", ms=100, after_ms=200)
    ok(all(g[0] for g in got), "all 22 channel frequencies")
    ok(all(g[1] for g in got), "1-14 narrow, 15-22 wide")
    ok(near(MHZ[0]), "wraps from 22 to 1")

    r.press("AB", after_ms=200)
    ok(near(MHZ[0]), "channel 1 has no repeater input")
    r.run_ms(2600)
    good = True
    for ch, inp in INPUT.items():
        r.keys(str(ch), after_ms=200)
        good &= near(MHZ[ch - 1])
        r.press("AB", after_ms=250)
        good &= near(inp)
        if ch == 20:
            shot("input")
        r.press("AB", after_ms=250)
        good &= near(MHZ[ch - 1])
        r.run_ms(1100)
    ok(good, "typed 15-22, and A/B switches each to its input and back")
    r.keys("10", after_ms=200)
    ok(near(MHZ[9]), "typing 1 0 gives channel 10")
    r.run_ms(1100)
    r.press("7", after_ms=200)
    ok(near(MHZ[6]), "typing 7 gives channel 7")

    r.rf.signals = [(462_650_000, 6000, -70)]
    r.press("*", after_ms=0)
    seen = set()

    def watch(n):
        # Twice the same in a row: once can be the tuning word half written.
        last = None
        for _ in range(n):
            r.run_ms(5)
            f = round(mhz(), 4)
            if f == last:
                seen.add(f)
            last = f

    watch(1400)
    ok(near(462.650) and speaker(), "scan stops on an active channel (19) and plays it")
    shot("scan")
    r.rf.signals = []
    watch(1800)
    ok(all(any(abs(f - m) < 0.0002 for f in seen) for m in MHZ), "the scan visits all 22 channels")
    ok(len(seen) == 22, "and nothing else")
    r.press("EXIT")

    r.keys("19", after_ms=200)
    r.run_ms(1100)
    r.press("MENU"); r.press("UP"); r.press("MENU")
    r.rf.signals = [(462_650_000, 6000, -70)]
    r.run_ms(700)
    ok(not speaker(), "tone squelch: silent without the tone")
    r.rf.signals = []
    r.run_ms(1500)
    r.rf.tone_match = True
    r.rf.signals = [(462_650_000, 6000, -70)]
    r.run_ms(2000)
    ok(speaker(), "tone squelch: opens with the tone, and stays open")
    shot("tone")
    r.rf.signals, r.rf.tone_match = [], False
    r.run_ms(1500)

    r.press("MENU"); r.press("0"); r.press("MENU")
    r.rf.signals = [(462_650_000, 6000, -70)]
    r.run_ms(2500)
    shot("heard")
    r.press("#", after_ms=300)
    shot("take")
    r.rf.signals = []
    r.run_ms(1500)
    if a.at1846s:
        r.rf.signals = [(462_650_000, 6000, -70)]
        r.run_ms(700)
        ok(speaker(), "# leaves the tone off: this chip can't read tones")
    else:
        # The channel now wants the 88.5 Hz just heard (REG_51's CTCSS word).
        before = r.rf.tone_match
        r.rf.signals = [(462_650_000, 6000, -70)]
        r.run_ms(500)
        muted = not speaker()
        r.rf.signals = []
        r.run_ms(1500)
        r.rf.tone_match = True
        r.rf.signals = [(462_650_000, 6000, -70)]
        r.run_ms(800)
        ok(muted and speaker(), "# makes the tone heard the channel's tone squelch")
        r.rf.tone_match = before
    r.rf.signals = []

    for k in ("PTT", "PTT"):
        r.press(k, ms=600)
    ok(not r.rf.keyed, "PTT never keyed the transmitter")
    r.press("EXIT", after_ms=1500)
    ok(near(146.52), "EXIT goes back to the main screen's frequency")
    keyed = r.rf.keyed
    r = start(bytes(r.nor.mem))
    ok(near(MHZ[18]), "the channel is remembered")
    shot("again")
    ok(not (keyed or r.rf.keyed), "nothing keyed in the whole run")
    print(f"PASS: {len(passed)} checks, {'AT1846S (UV-5G Plus)' if a.at1846s else 'FD6818B (UV-5RM)'}")


if __name__ == "__main__":
    main()
