"""The serial link: replies of the wrong length, and a port that goes away."""

import threading

import pytest
import serial

from packscope.bridge import BridgeError, SerialBridge
from packscope.core.contract import read_contract
from packscope.gammes.hikoki.protocol import reset_lockout

LIVE = bytes([0x01, 0x04, 0x1D, 0xCC, 0xD7, 0x00, 0x00, 0xFF])


class _ScriptSerial:
    """Answers each written frame with the next scripted byte string."""

    def __init__(self, *replies):
        self.replies, self.rx, self.timeout, self.writes = list(replies), b"", 1.0, []

    def reset_input_buffer(self):
        self.rx = b""

    def write(self, b):
        self.writes.append(bytes(b))
        self.rx += self.replies.pop(0) if self.replies else b""

    def flush(self):
        pass

    def read(self, n):
        out, self.rx = self.rx[:n], self.rx[n:]
        return out


def _bridge(stub):
    sb = SerialBridge.__new__(SerialBridge)      # skip opening a real port
    sb._ser = stub
    sb.lock = threading.RLock()
    return sb


def test_a_late_reply_of_another_length_is_not_taken_for_this_one():
    # The model reply (16 bytes) comes late, right before the live reply: both echo 0xCC.
    late, mine = b"\xcc\x10" + b"M" * 16, b"\xcc\x1d" + bytes(range(29))
    assert _bridge(_ScriptSerial(late + mine)).transaction(LIVE) == bytes(range(29))


def test_a_short_pack_reply_is_a_bridge_error_not_a_payload():
    with pytest.raises(BridgeError):
        _bridge(_ScriptSerial(b"\xcc\x02ab")).transaction(LIVE, retries=0)


def test_the_length_of_other_opcodes_is_the_device_s_own():
    # 0x10 / 0x11 declare their own length, a v1 contract is one byte.
    assert _bridge(_ScriptSerial(b"\x10\x01\xff")).transaction(
        bytes([0x01, 0x02, 0x00, 0x10, 0x03, 0xE9])) == b"\xff"
    assert read_contract(_bridge(_ScriptSerial(b"\x02\x01\x02"))).protocol == 2


class _Gone(_ScriptSerial):
    """The cable is pulled: every access to the port fails as pyserial reports it."""

    def __init__(self, at):
        super().__init__()
        self.at = at

    def write(self, b):
        super().write(b)
        if self.at == "write":
            raise serial.SerialException("ClearCommError failed")

    def read(self, n):
        raise serial.SerialException("device disconnected")


@pytest.mark.parametrize("at", ["write", "read"])
def test_an_unplugged_port_is_a_bridge_error(at):
    s = _Gone(at)
    with pytest.raises(BridgeError):
        _bridge(s).transaction(LIVE, retries=0)
    assert len(s.writes) == 1
    assert read_contract(_bridge(_Gone(at))) == (None, None, None)       # "never raises"


def test_a_port_lost_during_a_reset_leaves_the_outcome_unknown():
    s = _Gone("read")
    with pytest.raises(BridgeError, match="UNKNOWN"):
        reset_lockout(_bridge(s))
    assert len(s.writes) == 1                                            # never resent
