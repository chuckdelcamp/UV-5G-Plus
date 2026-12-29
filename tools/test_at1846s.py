"""Runs an at1846s firmware image in the emulator against a model of the
AT1846S, and checks receive and the transmit lock. No real radio is involved,
and the model covers registers only, not RF behaviour.

  python3 tools/test_at1846s.py image.bin release/apps [--expect-tx] [--shots DIR]

--expect-tx is the control: an at1846s-tx image must be seen transmitting,
or the check for the locked image proves nothing.
"""
import argparse
import os
import struct
from multiprocessing import Pool

import screen_emu as emu

PTT = "PTT"
emu.KEYS[PTT] = None  # PA10, read by the emulator but not in its table
APPS = {  # release app file: works on the AT1846S (see docs/UV-5G-PLUS.md)
    "0-settings": 0, "1-channels": 1, "2-locator": 2, "3-spectrum": 3, "4-band-sweep": 4,
    "6-satellite": 5, "7-scanner": 6, "8-fm-radio": 7, "10-fox-hunt": 8, "11-repeater-finder": 9,
    "12-band-scan": 10, "13-activity-log": 11, "15-signal-chart": 12, "16-pmr446": 13,
    "19-calculator": 14, "20-radio-calc": 15, "21-timer": 16, "22-radio-guide": 17, "23-snake": 18,
    "24-gmrs": 19,
}


class At1846s(emu.Rf):
    """Register file with the second page behind reg 0x7F, plus a record of
    every write that could put RF on the air."""

    def __init__(self):
        super().__init__()
        self.pages = {}
        self.log = []
        self.keyed = []

    def freq_hz(self):
        w = ((self.pages.get((0, 0x29), 0) & 0x3FFF) << 16) | self.pages.get((0, 0x2A), 0)
        return w * 1000 // 16

    def read(self, a):
        if a == 0x00:
            return 0x1846
        level = int(self.dbm())
        if a == 0x1B:
            return max(0, min(255, level + 137)) << 8 | 20
        if a == 0x1C:
            th = self.pages.get((0, 0x49), 0) >> 7 & 0x7F
            return (1 if level + 137 > th else 0) | (4 if self.tone_match else 0)
        return self.pages.get((self.pages.get((0, 0x7F), 0) & 1, a), 0)

    def sck_rise(self, sda):
        before = self.phase
        super().sck_rise(sda)
        if before == "w" and self.phase == "done":
            v, a = self.regs[self.addr], self.addr
            page = 0 if a == 0x7F else self.pages.get((0, 0x7F), 0) & 1
            self.pages[(page, a)] = v
            self.log.append((page, a, v))
            if page:
                return
            if a == 0x30 and v & 0x0040:
                self.keyed.append("tx_on")
            if a == 0x1F and (v >> 6 & 3 == 3 or v >> 8 & 3 == 3):
                self.keyed.append("tx_path")
            if a == 0x0A and v & 0x3F:
                self.keyed.append("pa_bias")


def crc16(data):
    c = 0
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def boot(image, nor=None):
    r = emu.Radio(image, nor=nor)
    r.rf = At1846s()
    r.run_ms(2500)
    return r


def channel(rx_hz, tx_hz, name):
    """Kestrel's (the factory's) 32-byte record; built by screenshots.py."""
    import screenshots
    recs = bytes(screenshots.channel_records())
    rec = bytearray(recs[:32])
    bcd = lambda hz: bytes.fromhex(f"{hz // 10:08d}")[::-1]
    rec[0:4], rec[4:8] = bcd(rx_hz), bcd(tx_hz)
    rec[20:32] = name.encode().ljust(12, b"\xff")
    return bytes(rec)


def unlock_nor(image, base):
    """The user's own TX lock off (settings byte 3), so only the build's lock
    is left. A setting is changed on the keypad first to get a saved record."""
    r = boot(image, base)
    r.hold("6"); r.press("UP"); r.press("MENU", after_ms=3000)
    nor, n = bytearray(r.nor.mem), 0
    for a in range(0x8000, 0xF000):
        rec = nor[a:a + 168]
        if rec[3] == 1 and rec != b"\xff" * 168:
            for order in ("<H", ">H"):
                if struct.unpack(order, nor[a + 168:a + 170])[0] == crc16(rec):
                    rec[3] = 0
                    nor[a:a + 170] = rec + struct.pack(order, crc16(rec))
                    n += 1
                    break
    assert n, "no saved settings record found"
    return bytes(nor)


def run_app(job):
    """Opens one app, checks it took over the screen, and presses keys, PTT
    included."""
    image, nor, name, slot, shots = job
    r = boot(image, nor)
    r.rf.signals = [(146_520_000, 8000, -60), (446_100_000, 8000, -75)]
    home = bytes(r.rgb())
    r.press("MENU", after_ms=400)
    for _ in range(slot):
        r.press("DOWN", after_ms=150)
    menu = bytes(r.rgb())
    r.press("MENU", after_ms=1500)
    screen = bytes(r.rgb())
    assert screen not in (home, menu), f"{name} did not open"
    if shots:
        r.save_png(os.path.join(shots, name + ".png"))
    for key in ("MENU", "5", PTT, "SIDE1", "UP", PTT, "EXIT"):
        r.press(key, after_ms=200)
    return name, sorted(set(r.rf.keyed))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image"); ap.add_argument("apps")
    ap.add_argument("--expect-tx", action="store_true")
    ap.add_argument("--shots")
    a = ap.parse_args()

    base = bytearray(b"\xff" * emu.NOR_SIZE)
    base[0:32] = channel(146_520_000, 146_520_000, "TEST 2M")
    # Made-up calibration (a real radio's differs): PA bias, squelch open and
    # close tables in the AT1846S's RSSI units (dBm + 137), zero band offsets.
    base[0xF000:0xF0C0] = b"\x20" * 0xC0
    base[0xF0C0:0xF0CA] = bytes([0, 16, 18, 20, 22, 24, 26, 28, 30, 32])
    base[0xF0D0:0xF0DA] = bytes([0, 14, 16, 18, 20, 22, 24, 26, 28, 30])
    base[0xF0E0:0xF120] = b"\x00" * 0x40
    base = bytes(base)

    r = boot(a.image, base)
    f = r.rf.freq_hz()
    print(f"boot: tuned {f / 1e6:.4f} MHz, {len(r.rf.log)} register writes")
    assert 136e6 <= f < 520e6
    assert r.rf.pages[(0, 0x30)] & 0x60 == 0x20, "not in receive"
    if a.shots:
        r.save_png(os.path.join(a.shots, "idle.png"))
    assert not r.odt["B"] >> 7 & 1, "speaker on with no signal"
    r.rf.rssi_dbm = -70
    r.run_ms(800)
    assert r.odt["B"] >> 7 & 1, "squelch did not open on a -70 dBm signal"
    assert r.rf.pages[(0, 0x44)] & 0xFF, "receive volume is 0"
    if a.shots:
        r.save_png(os.path.join(a.shots, "receiving.png"))
    r.rf.rssi_dbm = -128
    r.run_ms(1500)
    assert not r.odt["B"] >> 7 & 1, "squelch did not close"
    print("receive: squelch opens at -70 dBm and closes again")

    b = boot(a.image, base[:0xF000] + b"\xff" * 0x1000 + base[0x10000:])
    b.run_ms(300)
    assert not b.odt["B"] >> 7 & 1, "blank calibration: speaker on with no signal"
    b.rf.rssi_dbm = -100
    b.run_ms(800)
    assert b.odt["B"] >> 7 & 1, "blank calibration: squelch did not open at -100 dBm"
    print("blank calibration: the default squelch levels work")

    t = boot(a.image, unlock_nor(a.image, base))
    t.rf.keyed.clear()
    t.press(PTT, ms=700)
    print("PTT, user TX lock off:", sorted(set(t.rf.keyed)) or "nothing keyed")
    if a.shots:
        t.press(PTT, ms=300, after_ms=0); t.save_png(os.path.join(a.shots, "ptt.png"))
    if a.expect_tx:
        assert {"tx_on", "tx_path"} <= set(t.rf.keyed), "control failed: TX not detected"
        print("PASS (control: transmit detected)")
        return

    nor = bytearray(t.nor.mem)
    for name, slot in APPS.items():
        d = open(os.path.join(a.apps, name + ".app"), "rb").read()
        b = emu.slot_addr(slot)
        nor[b:b + emu.SLOT_SIZE] = d.ljust(emu.SLOT_SIZE, b"\xff")
    with Pool(min(6, os.cpu_count() or 1)) as pool:
        jobs = [(a.image, bytes(nor), n, s, a.shots) for n, s in APPS.items()]
        for name, keyed in pool.imap(run_app, jobs):
            assert not keyed, (name, keyed)
            print(f"app {name}: opened, nothing keyed", flush=True)
    assert not (r.rf.keyed or t.rf.keyed)
    print("PASS: no register write could transmit")


if __name__ == "__main__":
    main()
