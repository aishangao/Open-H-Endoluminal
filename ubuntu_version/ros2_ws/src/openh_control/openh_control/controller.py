"""Hardware-independent 50 Hz control callback. All angles in degrees."""
from dataclasses import dataclass
import math

import numpy as np

from . import kinematics as k
from .calibration import Axis, CENTER, ENVELOPES
from .state_machine import DEADZONE, Pad, Session, State
from .workspace_limits import scan

PERIOD = 1 / 50
SPEED = 2.0
TIMEOUT = 0.1


@dataclass(frozen=True)
class Ack:
    stamp: float
    pulses: tuple[int, int]  # (0, 0) for confirmed standby
    rtt_ms: float = 0.


@dataclass(frozen=True)
class Command:
    state: State
    target: tuple[int, int] | None
    reason: str = ""


class Controller:
    def __init__(self, initial, *, loaded):
        self.initial = np.array(initial, dtype=float)
        if self.initial.shape != (2,):
            raise ValueError("Expected left and right crank angles")
        self.home = k.forward(self.initial)
        self.limit = k.LIMIT if loaded else 15.
        if np.linalg.norm(self.home) > self.limit + 1e-9:
            raise ValueError("Home outside mode limit")
        self.axes = tuple(Axis.nominal(float(a), e) for a, e in
                          zip(self.initial, ENVELOPES if loaded else (None, None)))
        self.bounds = tuple(axis.degrees for axis in self.axes)
        self.limits = tuple((axis.low, CENTER, axis.high) for axis in self.axes)
        self.xy = self.home.copy()
        self.angles = self.initial.copy()
        self.session = Session()
        self.last_tick = None
        self.output_acknowledged = False
        self.target = None
        self.reason = ""

    def stop(self, reason="stop requested"):
        self.session.state = State.STOPPED
        self.reason = reason
        self.target = None
        return Command(State.STOPPED, None, reason)

    def tick(self, now: float, pad: Pad | None, ack: Ack | None, *, focused=True):
        """Call after standby handshake. Missing input or ACK ends this session."""
        if self.session.state == State.STOPPED:
            return Command(State.STOPPED, None, self.reason)
        dt = PERIOD if self.last_tick is None else now - self.last_tick
        self.last_tick = now
        if not focused or not 0 < dt <= TIMEOUT:
            return self.stop("focus or control period")
        if (pad is None or not 0 <= now - pad.stamp < TIMEOUT
                or not all(-1 <= v <= 1 for v in (pad.x, pad.y))):
            return self.stop("missing, stale or invalid input")
        if (ack is None or not 0 <= now - ack.stamp < TIMEOUT
                or not 0 <= ack.rtt_ms < 100):
            return self.stop("missing or late ACK")
        if ack.pulses == (0, 0):
            if self.output_acknowledged:
                return self.stop("unexpected return to standby")
        else:
            if (self.target is None or len(ack.pulses) != 2 or
                    any(not axis.low <= p <= axis.high for axis, p in zip(self.axes, ack.pulses))):
                return self.stop("unexpected ACK")
            self.output_acknowledged = True
        state = self.session.update(pad)
        if state == State.ACTIVE and self.target is None:
            self.target = (CENTER, CENTER)
        if self.target is None or state == State.PAUSED:
            return Command(state, self.target)
        if ack.pulses != self.target:
            return Command(state, self.target, "waiting for ACK")

        returning = state == State.RETURNING
        offset = self.home - self.xy if returning else np.array([pad.x, pad.y])
        radius = math.hypot(*offset)
        if returning and radius == 0:
            self.session.state = State.ACTIVE
            return Command(State.ACTIVE, self.target, "home acknowledged")
        if not returning and radius <= DEADZONE:
            return Command(state, self.target)
        direction = offset / radius
        _, travel = scan(k.drive, self.xy, direction, self.limit, self.bounds)
        step = min(SPEED * dt, radius) if returning else SPEED * dt
        if returning and travel[1] + 1e-9 < step:
            return self.stop("return path blocked")
        step = min(step, travel[1])
        if step <= 1e-9 and not returning:
            return Command(state, self.target, "soft limit")
        arrived = returning and radius <= step + 1e-9
        candidate = self.home.copy() if arrived else self.xy + step * direction
        try:
            angles = k.inverse(candidate)
            if arrived:
                angles = self.initial.copy()
            pulses = tuple(axis.pulse(a) for axis, a in zip(self.axes, angles))
        except ValueError as error:
            if returning:
                return self.stop(str(error))
            return Command(state, self.target, "soft limit")
        self.xy, self.angles, self.target = candidate, angles, pulses
        return Command(state, pulses)
