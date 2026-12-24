"""Seeded faults between the real SerialBridge and a mocked device, for test_fuzz_*.py.

``FaultySerial`` stands in for ``serial.Serial``: the device answers every frame, then ONE fault picked
by the caller's ``random.Random`` may hit that reply. The faults are those a USB serial link and a busy
device can produce: a reply that is missing, cut, late (it arrives in front of the next one), sent
twice, preceded by junk, with a wrong header byte, or a port that disappears.

``MockLxtDevice`` answers as PocketOBI's serviceBridge() (bridge.cpp): the echo, then the length asked
for (40 at most), then the pack's bytes. Its pack is one of the app's demo packs, and it applies an
unlock the way a pack does: a frame written while armed is kept by the store command.
"""

from __future__ import annotations

import serial

from packscope.bridge import SerialBridge
from packscope.gammes.makita import protocol as lxt

FAULTS = ("drop", "cut", "late", "twice", "junk", "echo", "length", "gone")


class MockLxtDevice:
    def __init__(self, pack):
        self.tx = bytearray()
        self.frames = []
        self.stored = []            # (ROM id, frame) of every store that wrote a pack
        self.on_frame = None        # called before each frame is answered (to swap the pack)
        self.attach(pack)

    def attach(self, pack):
        """``pack`` = a FakeBridge from gammes.makita.demo, or None for no pack."""
        self.pack, self._armed, self._pending = pack, False, None

    @property
    def rom_msg(self):
        return self.pack._responses[lxt.READ_MSG_CMD[3:]] if self.pack else b"\xff" * 40

    def feed(self, data):
        frame = bytes(data)
        if self.on_frame:
            self.on_frame(self, frame)
        self.frames.append(frame)
        n, cmd = min(frame[2], 40), frame[3]
        if cmd == 0x02:
            out = bytes([2, 1, 5])
        elif self.pack is None:
            out = b"\xff" * n
        else:
            self._write(frame)
            out = self.pack.transaction(frame)
        self.tx += bytes([cmd, frame[2]]) + (out + b"\xff" * n)[:n]

    def _write(self, frame):
        if frame == lxt.ARM_CMD:
            self._armed = True
        elif frame[3:6] == b"\x33\x0f\x00":
            self._pending = frame[6:38] if self._armed else None
        elif frame == lxt.STORE_CMD and self._pending is not None:
            rom = self.rom_msg[:8]
            self.stored.append((rom, self._pending))
            self.pack.add(lxt.READ_MSG_CMD, rom + self._pending)
            self._armed, self._pending = False, None


class FaultySerial:
    """``rate`` = the share of replies hit by a fault from ``faults``; ``rng`` decides everything."""

    def __init__(self, device, rng, rate=0.0, faults=FAULTS):
        self.device, self.rng, self.rate, self.faults = device, rng, rate, faults
        self.port = self.baudrate = self.timeout = None
        self.dtr = self.rts = False
        self.held = b""             # a late reply, on its way
        self.hits = []              # the faults applied since the last clear

    def open(self):
        pass

    def close(self):
        pass

    def flush(self):
        pass

    def reset_input_buffer(self):
        self.device.tx.clear()

    def write(self, data):
        self.device.feed(data)
        reply = bytes(self.device.tx)
        self.device.tx.clear()
        fault = self.rng.choice(self.faults) if self.rng.random() < self.rate else None
        out, self.held = self.held, b""
        if fault:
            self.hits.append(fault)
        if fault == "late":
            self.held = reply
            reply = b""
        elif fault == "drop":
            reply = b""
        elif fault == "cut":
            reply = reply[:self.rng.randrange(len(reply))]
        elif fault == "twice":
            reply += reply
        elif fault == "junk":
            reply = self.rng.randbytes(self.rng.randint(1, 6)) + reply
        elif fault == "echo":
            reply = bytes([reply[0] ^ (1 << self.rng.randrange(8))]) + reply[1:]
        elif fault == "length":
            reply = reply[:1] + bytes([self.rng.randrange(256)]) + reply[2:]
        elif fault == "gone":
            raise serial.SerialException("device disconnected")
        self.device.tx += out + reply
        return len(data)

    def read(self, n):
        out = bytes(self.device.tx[:n])
        del self.device.tx[:n]
        return out


class NoiseSerial(FaultySerial):
    """No device at all: whatever is written, arbitrary bytes come back."""

    def __init__(self, rng):
        super().__init__(None, rng)
        self.buf = b""

    def reset_input_buffer(self):
        self.buf = b""

    def write(self, data):
        n = self.rng.randrange(80)
        self.buf = self.rng.choice((
            self.rng.randbytes(n),
            bytes([data[3], self.rng.randrange(80)]) + self.rng.randbytes(n),    # a likely header
            bytes([data[3], min(data[2], 40)]) + self.rng.randbytes(40)))        # a perfect one
        return len(data)

    def read(self, n):
        out, self.buf = self.buf[:n], self.buf[n:]
        return out


def open_bridge(monkeypatch, ser) -> SerialBridge:
    """The real SerialBridge on ``ser``, without its real-time pauses."""
    monkeypatch.setattr(serial, "Serial", lambda: ser)
    monkeypatch.setattr("packscope.bridge.time.sleep", lambda s: None)
    return SerialBridge("COM-FUZZ")
