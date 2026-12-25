"""One control session. Times are monotonic seconds."""
from dataclasses import dataclass
from enum import Enum, auto
import math

DEADZONE = 0.10
CONFIRM_SECONDS = 2.0


@dataclass(frozen=True)
class Pad:
    stamp: float
    x: float = 0.
    y: float = 0.
    lb: bool = False
    down: bool = False


class State(Enum):
    CONFIRM = auto()
    RELEASE = auto()
    READY = auto()
    ACTIVE = auto()
    RETURNING = auto()
    PAUSED = auto()
    STOPPED = auto()


class Session:
    def __init__(self):
        self.state = State.CONFIRM
        self.hold_since = None
        self.previous_lb = None
        self.previous_down = False

    def update(self, pad):
        centered = math.hypot(pad.x, pad.y) <= DEADZONE
        press = self.previous_lb is False and pad.lb
        home = pad.down and not self.previous_down
        self.previous_lb, self.previous_down = pad.lb, pad.down

        if self.state == State.CONFIRM:
            if not centered or not pad.lb:
                self.hold_since = None
            elif press:
                self.hold_since = pad.stamp
            elif self.hold_since is not None and pad.stamp >= self.hold_since + CONFIRM_SECONDS:
                self.state = State.RELEASE
        elif self.state == State.RELEASE:
            if centered and not pad.lb:
                self.state = State.READY
        elif self.state in (State.READY, State.PAUSED):
            if centered and press:
                self.state = State.ACTIVE
        elif self.state in (State.ACTIVE, State.RETURNING):
            if not pad.lb or (self.state == State.RETURNING and not centered):
                self.state = State.PAUSED
            elif centered and home:
                self.state = State.RETURNING
        return self.state
