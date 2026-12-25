"""Single-owner USB worker. Construction and imports never open a device."""
import os
import threading
import time

from .controller import Ack, Command, TIMEOUT
from .protocol import OFF, SIZE, ZERO, encode, next_frame, validate_limits, verify
from .state_machine import State


def find_port():
    from serial.tools import list_ports
    devices = [p.device for p in list_ports.comports()
               if (p.vid, p.pid) == (0x303A, 0x1001)]
    if len(devices) != 1:
        raise OSError(f"Found {len(devices)} ESP ports, specify one explicitly")
    return devices[0]


def open_port(device):
    import serial
    return serial.Serial(device or find_port(), 115200, timeout=.005,
                         write_timeout=.03, exclusive=True if os.name == "posix" else None)


class UsbTransport(threading.Thread):
    """One thread per session. Always stop and join before replacing it."""

    def __init__(self, limits, device=None, *, opener=open_port):
        super().__init__(name="openh-usb", daemon=False)
        self.limits = validate_limits(limits)
        self.device = device
        self.opener = opener
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._ack = None
        self._target = None
        self._expires = None
        self._token = self._seq = 0
        self.stop_confirmed = False
        self.reason = ""

    @property
    def ack(self):
        with self._lock:
            return None if self._cancel.is_set() else self._ack

    def stop(self, reason="stop requested"):
        with self._lock:
            if not self._cancel.is_set():
                self.reason = reason
                self._cancel.set()

    def submit(self, command: Command, stamp: float):
        """stamp is the original controller tick time, never the retry time."""
        if command.state == State.STOPPED:
            self.stop(command.reason)
            return
        with self._lock:
            if self._cancel.is_set():
                return
            now = time.monotonic()
            active = command.state in (State.ACTIVE, State.RETURNING, State.PAUSED)
            if (self._ack is None or not 0 <= now-stamp < TIMEOUT
                    or (self._expires is not None and
                        (now >= self._expires or stamp + TIMEOUT < self._expires))):
                self.reason = "stale or premature command"
            elif active != (command.target is not None) or (self._target and not active):
                self.reason = "invalid command state"
            else:
                self._target = command.target
                if active:
                    self._expires = stamp + TIMEOUT
                return
            self._cancel.set()

    def _check(self):
        if self._cancel.is_set():
            raise InterruptedError("cancelled")
        if self._expires is not None and time.monotonic() >= self._expires:
            raise TimeoutError("command expired")

    def _exchange(self, port, tag, values=ZERO):
        stopping = tag == b"STP?"
        packet = encode(tag, self._token, self._seq, values)
        if not stopping:
            self._check()
        deadline = time.monotonic() + TIMEOUT
        if port.write(packet) != SIZE:
            raise OSError("incomplete USB write")
        data = bytearray()
        # A stop can interrupt a partial ACK. Discard only that preceding reply.
        expected = encode(b"STP!", self._token, self._seq) if stopping else None
        while True:
            if not stopping:
                self._check()
            data.extend(port.read(SIZE - len(data)))
            if time.monotonic() >= deadline:
                raise TimeoutError(f"{tag!r} ACK timeout")
            if len(data) == SIZE:
                if stopping and data != expected:
                    del data[0]
                    continue
                self._token = verify(packet, data)
                self._seq += 1
                return

    def _serve(self, port):
        config = tuple(v for axis in self.limits for v in axis)
        self._exchange(port, b"CFG?", config)
        pulses = OFF
        while not self._cancel.is_set():
            with self._lock:
                self._check()
                target = self._target
            tag, values = next_frame(self.limits, pulses, target)
            start = time.monotonic()
            self._exchange(port, tag, values)
            end = time.monotonic()
            pulses = values[:2]
            with self._lock:
                self._ack = Ack(end, pulses, (end-start)*1000)
            # Firmware requires 20 ms between changed pairs.
            self._cancel.wait(.021)

    def run(self):
        if self._cancel.is_set():
            return
        try:
            with self.opener(self.device) as port:
                if self._cancel.wait(.3):
                    return
                port.reset_input_buffer()
                try:
                    self._serve(port)
                except Exception as exc:
                    self.stop(str(exc))
                finally:
                    self._exchange(port, b"STP?")
                    self.stop_confirmed = True
        except Exception as exc:
            self.stop(str(exc))
