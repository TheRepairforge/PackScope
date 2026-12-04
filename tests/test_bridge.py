"""Bridge serialisation: the UI runs each bridge call on its own thread, so two round trips
must never interleave on the wire (one would steal the other's reply), and a multi-frame
sequence held with ``exclusive()`` must not be split by another thread's frame."""

import os
import sys
import threading
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from packscope.bridge import FakeBridge, SerialBridge, exclusive  # noqa: E402


class _EchoSerial:
    """A serial port that answers each written frame with [cmd, 2, cmd, thread-tag], one
    byte per read() call and slowly, so an unserialised second writer would land mid-reply.
    Every write and read is logged with the calling thread's name."""

    def __init__(self):
        self.timeout = 1.0
        self.log = []
        self._pending = b""
        self._guard = threading.Lock()   # protects the stub's own state, not the protocol

    def reset_input_buffer(self):
        pass

    def write(self, b):
        b = bytes(b)
        with self._guard:
            self.log.append(("w", threading.current_thread().name, b[3]))
            self._pending = bytes([b[3], 2, b[3], b[4]])

    def flush(self):
        pass

    def read(self, n):
        out = b""
        for _ in range(n):
            time.sleep(0.002)            # widen the window a concurrent writer would need
            with self._guard:
                if not self._pending:
                    break
                out += self._pending[:1]
                self._pending = self._pending[1:]
                self.log.append(("r", threading.current_thread().name, out[-1]))
        return out


def _serial_bridge(stub):
    sb = SerialBridge.__new__(SerialBridge)      # skip opening a real port
    sb._ser = stub
    sb.lock = threading.RLock()
    return sb


def _run_threads(target, names):
    threads = [threading.Thread(target=target, name=n) for n in names]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    return threads


def test_two_threads_never_interleave_frames():
    stub = _EchoSerial()
    bridge = _serial_bridge(stub)
    results, errors = {}, []

    def worker():
        name = threading.current_thread().name
        tag = 0xA0 if name == "A" else 0xB0
        cmd = 0x10 if name == "A" else 0x11
        got = []
        try:
            for i in range(20):
                got.append(bridge.transaction(bytes([0x01, 0x01, 0x02, cmd, tag + (i % 16)]),
                                              retries=0))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        results[name] = (cmd, tag, got)

    _run_threads(worker, ["A", "B"])
    assert not errors, errors
    # Each thread got its own replies, in order.
    for cmd, tag, got in results.values():
        assert got == [bytes([cmd, tag + (i % 16)]) for i in range(20)]
    # On the wire: after a write, every read until the next write belongs to the writer.
    owner = None
    for kind, who, _ in stub.log:
        if kind == "w":
            owner = who
        else:
            assert who == owner, "a reply was read by a thread that did not send the frame"
    # And the four bytes of a reply are read before anyone writes again.
    writes = [i for i, e in enumerate(stub.log) if e[0] == "w"]
    for a, b in zip(writes, writes[1:] + [len(stub.log)]):
        assert b - a == 1 + 4


def test_exclusive_keeps_a_sequence_whole():
    fb = FakeBridge()
    seq = [bytes([0x01, 0x00, 0x00, c]) for c in (0x21, 0x22, 0x23)]
    other = bytes([0x01, 0x00, 0x00, 0x99])
    started = threading.Event()

    def holder():
        with exclusive(fb):
            for f in seq:
                fb.transaction(f)
                started.set()
                time.sleep(0.02)         # the other thread is trying to send right now

    def intruder():
        started.wait(2)
        fb.transaction(other)

    t1 = threading.Thread(target=holder)
    t2 = threading.Thread(target=intruder)
    t1.start(); t2.start(); t1.join(5); t2.join(5)
    assert fb.sent == seq + [other]


def test_exclusive_is_reentrant_and_tolerates_lockless_doubles():
    fb = FakeBridge()
    with exclusive(fb):
        with exclusive(fb):
            fb.transaction(bytes([0x01, 0x00, 0x00, 0x01]))   # RLock: no self-deadlock
    assert len(fb.sent) == 1

    class Bare:
        def transaction(self, frame, retries=0, timeout=None):
            return b""
    with exclusive(Bare()):
        pass
