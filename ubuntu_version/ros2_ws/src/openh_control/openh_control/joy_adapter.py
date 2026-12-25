"""Standard game_controller_node layout. No ROS imports or device access."""
from dataclasses import replace
import math

from .controller import TIMEOUT
from .state_machine import DEADZONE, Pad


class JoyAdapter:
    """Use from one executor thread. Do not refresh time on cached samples."""

    def __init__(self):
        self.latest = None
        self.source_ns = None
        self.released = False
        self.down_edge = False

    def receive(self, message, ros_ns, now):
        stamp = message.header.stamp
        source = stamp.sec * 1_000_000_000 + stamp.nanosec
        age = (ros_ns - source) / 1e9
        if source <= 0 or not 0 <= age < TIMEOUT:
            raise ValueError("invalid or stale Joy timestamp")
        if self.source_ns is not None and source < self.source_ns:
            raise ValueError("out-of-order Joy input")
        if len(message.axes) < 2 or len(message.buttons) <= 12:
            raise ValueError("expected game_controller_node layout")
        # SDL controller mapping publishes positive left/up. Model uses right/up.
        x, y = -message.axes[0], message.axes[1]
        lb, down = message.buttons[9], message.buttons[12]
        if not (-1 <= x <= 1 and -1 <= y <= 1 and lb in (0, 1) and down in (0, 1)):
            raise ValueError("invalid Joy axis or button")
        if source == self.source_ns:
            return
        old = self.latest
        self.latest = Pad(now - age, x, y, bool(lb), bool(down))
        self.source_ns = source
        if old and old.lb and not lb:
            self.released = True
        if not lb or math.hypot(x, y) > DEADZONE:
            self.down_edge = False
        elif old and old.lb and down and not old.down:
            self.down_edge = True

    def sample(self):
        # Preserve a release or short home tap delivered between timer ticks.
        pad = self.latest
        if self.released:
            pad = replace(pad, lb=False, down=False)
        elif self.down_edge:
            pad = replace(pad, down=True)
        self.released = self.down_edge = False
        return pad
