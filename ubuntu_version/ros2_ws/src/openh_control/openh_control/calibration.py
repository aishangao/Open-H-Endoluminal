"""Single-point command estimate. No position feedback."""
from dataclasses import dataclass
import math

ENVELOPES = ((42., 123.), (57., 138.))
SLOPE = 2000 / 180
CENTER = 1500


@dataclass(frozen=True)
class Axis:
    home: float
    low: int
    high: int

    @classmethod
    def nominal(cls, home, envelope=None):
        low, high = 1400, 1600
        if envelope is not None:
            low = math.floor(CENTER + (envelope[0] - home) * SLOPE)
            high = math.ceil(CENTER + (envelope[1] - home) * SLOPE)
        if not math.isfinite(home) or not 500 <= low <= CENTER <= high <= 2500:
            raise ValueError("Invalid installation angle or pulse envelope")
        return cls(home, low, high)

    @property
    def degrees(self):
        return tuple(self.home + (us - CENTER) / SLOPE for us in (self.low, self.high))

    def pulse(self, angle):
        low, high = self.degrees
        value = CENTER + (angle - self.home) * SLOPE
        if not low <= angle <= high or not self.low <= round(value) <= self.high:
            raise ValueError("Crank outside nominal limits")
        return round(value)
