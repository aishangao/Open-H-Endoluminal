"""No device access: an independent wire-format peer with fragmented reads."""
import struct
import threading
import time
import unittest
import zlib
from unittest.mock import patch
from types import SimpleNamespace

from openh_control.controller import Command, Controller
from openh_control.protocol import OFF, encode, next_frame, verify
from openh_control.state_machine import State
from openh_control.transport import UsbTransport, find_port

LIMITS = ((1400, 1500, 1600),) * 2


class Peer:
    def __init__(self):
        self.buffer = bytearray()
        self.frames = []
        self.token = self.seq = 0
        self.idle = threading.Event()
        self.closed = False
        self.fail = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True

    def reset_input_buffer(self):
        self.buffer.clear()

    def write(self, packet):
        tag, token, seq, *values, crc = struct.unpack(">4sII6HI", packet)
        assert zlib.crc32(packet[:-4]) == crc
        self.frames.append((tag, tuple(values), time.monotonic()))
        if tag != b"STP?":
            assert (token, seq) == (self.token, self.seq)
            self.token = token = self.token + 17
            self.seq += 1
        reply = struct.pack(">4sII6H", tag[:3]+b"!", token, seq, *values)
        reply += struct.pack(">I", zlib.crc32(reply))
        if tag == b"IDL?":
            self.idle.set()
            if self.fail == "partial":
                reply = reply[:11]
            elif self.fail == "crc":
                reply = reply[:-1] + bytes([reply[-1] ^ 1])
            elif self.fail == "short":
                return 3
        if self.fail == "disconnect" and tag != b"CFG?":
            raise OSError("disconnected")
        self.buffer.extend(reply)
        return len(packet)

    def read(self, n):
        if not self.buffer:
            time.sleep(.001)
        n = min(5, n)
        data = self.buffer[:n]
        del self.buffer[:n]
        return data


class UsbTests(unittest.TestCase):
    def start_link(self, fail=None):
        self.peer = Peer()
        self.peer.fail = fail
        self.link = UsbTransport(Controller([89, 91], loaded=False).limits,
                                 opener=lambda _: self.peer)
        self.link.start()
        self.addCleanup(self.close)
        self.assertTrue(self.peer.idle.wait(2))

    def close(self):
        self.link.stop()
        self.link.join(2)
        self.assertFalse(self.link.is_alive())
        self.assertTrue(self.peer.closed)

    def wait_ack(self, pair):
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            ack = self.link.ack
            if ack and ack.pulses == pair:
                return
            time.sleep(.001)
        self.fail(self.link.reason or "no ACK")

    def test_handshake_steps_and_stop(self):
        self.start_link()
        self.wait_ack(OFF)
        self.link.submit(Command(State.ACTIVE, (1500, 1500)), time.monotonic())
        self.wait_ack((1500, 1500))
        self.link.submit(Command(State.ACTIVE, (1502, 1498)), time.monotonic())
        self.wait_ack((1502, 1498))
        self.link.submit(Command(State.STOPPED, None), time.monotonic())
        self.close()
        self.assertTrue(self.link.stop_confirmed)
        frames = self.peer.frames
        self.assertEqual(frames[0][:2], (b"CFG?", LIMITS[0]*2))
        self.assertEqual(frames[-1][0], b"STP?")
        output = [f for f in frames if f[0] in (b"ARM?", b"PWM?")]
        self.assertEqual(output[0][0], b"ARM?")
        self.assertIn((1501, 1499), [v[:2] for _, v, _ in output])
        for a, b in zip(output, output[1:]):
            self.assertGreaterEqual(b[2]-a[2], .020)

    def test_no_renewal_stops_even_with_good_acks(self):
        self.start_link()
        self.wait_ack(OFF)
        self.link.submit(Command(State.ACTIVE, (1500, 1500)), time.monotonic())
        self.link.join(1)
        self.assertTrue(self.link.stop_confirmed)
        self.assertIn("expired", self.link.reason)
        self.assertIsNone(self.link.ack)

    def test_faults(self):
        for fault in ("crc", "partial", "short", "disconnect"):
            with self.subTest(fault=fault):
                self.start_link(fault)
                self.link.join(1)
                self.assertFalse(self.link.is_alive())
                self.assertTrue(self.link.reason)
                self.assertEqual(self.peer.frames[-1][0], b"STP?")
                self.assertEqual(self.link.stop_confirmed, fault != "disconnect")

    def test_stop_during_fragmented_ack(self):
        self.start_link("partial")
        self.close()
        self.assertTrue(self.link.stop_confirmed)

    def test_reject_invalid_commands(self):
        for pair in ((1501, 1500), (1500,), (1500., 1500)):
            with self.assertRaises(ValueError):
                next_frame(LIMITS, OFF, pair)
        for pair in (None, (1500, 1601)):
            with self.assertRaises(ValueError):
                next_frame(LIMITS, (1500, 1500), pair)
        with self.assertRaises(ValueError):
            UsbTransport(((499, 1500, 1600),)*2)

    def test_ack_identity(self):
        request = encode(b"IDL?", 1, 2)
        for reply in (encode(b"IDL!", 0, 2), encode(b"IDL!", 3, 1),
                      encode(b"PWM!", 3, 2), encode(b"IDL!", 3, 2, (1,)*6),
                      encode(b"IDL!", 3, 2)[:-1]):
            with self.assertRaises(ValueError):
                verify(request, reply)
        with self.assertRaises(ValueError):
            verify(encode(b"STP?", 3, 4), encode(b"STP!", 2, 4))

    @patch("serial.tools.list_ports.comports")
    def test_discovery(self, ports):
        device = SimpleNamespace(vid=0x303A, pid=0x1001, device="mock")
        ports.return_value = [device]
        self.assertEqual(find_port(), "mock")
        for ports.return_value in ([], [device, device]):
            with self.assertRaises(OSError):
                find_port()
