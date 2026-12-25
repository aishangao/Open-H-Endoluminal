import unittest

import numpy as np

from openh_control.controller import Ack, Controller, PERIOD
from openh_control.state_machine import Pad, State


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.c = Controller([89, 91], loaded=True)
        self.n = 0

    def tick(self, lb=True, x=0., y=0., down=False, ack=None):
        now = self.n * PERIOD
        self.n += 1
        result = self.c.tick(now, Pad(now, x, y, lb, down),
                             Ack(now, ack or self.c.target or (0, 0)))
        self.assertNotEqual(result.state, State.STOPPED, result.reason)
        return result

    def arm(self):
        self.tick(False)
        for _ in range(100):
            self.assertIsNone(self.tick().target)
        self.assertEqual(self.tick().state, State.RELEASE)
        self.assertEqual(self.tick(False).state, State.READY)
        self.assertEqual(self.tick().target, (1500, 1500))

    def test_confirmation_interrupted(self):
        for _ in range(110):
            self.assertEqual(self.tick().state, State.CONFIRM)
        self.tick(False)
        for _ in range(60):
            self.tick()
        self.tick(x=.2)
        for _ in range(110):
            self.assertEqual(self.tick().state, State.CONFIRM)

    def test_motion_and_pause(self):
        self.arm()
        self.tick(x=.1)
        np.testing.assert_array_equal(self.c.xy, self.c.home)
        for _ in range(50):
            self.tick(x=.3, y=.4)
        np.testing.assert_allclose(self.c.xy - self.c.home, [1.2, 1.6])
        target = self.c.target
        self.assertEqual(self.tick(False).target, target)
        self.assertEqual(self.tick(x=.3).state, State.PAUSED)
        self.tick(False)
        self.assertEqual(self.tick().state, State.ACTIVE)

    def test_ack_and_return(self):
        self.arm()
        for _ in range(10):
            self.tick(x=1.)
        xy = self.c.xy.copy()
        self.tick(x=1., ack=(1500, 1500))
        np.testing.assert_array_equal(xy, self.c.xy)
        self.assertEqual(self.tick(down=True).state, State.RETURNING)
        for _ in range(12):
            self.tick(down=True)
        np.testing.assert_array_equal(self.c.xy, self.c.home)
        self.assertEqual(self.c.target, (1500, 1500))
        self.assertEqual(self.c.session.state, State.ACTIVE)

    def test_cancel_return(self):
        self.arm()
        for _ in range(10):
            self.tick(y=1.)
        self.tick(down=True)
        before = self.c.target
        self.assertEqual(self.tick(x=.5).state, State.PAUSED)
        self.assertEqual(self.c.target, before)
        self.tick(False)
        self.tick()
        self.tick(down=True)
        self.assertEqual(self.tick(False).state, State.PAUSED)

    def test_timeout_latches(self):
        for fault in ('stale', 'missing', 'ack', 'focus', 'period', 'nan'):
            self.setUp()
            self.arm()
            now = self.n * PERIOD
            pad = Pad(now, lb=True)
            ack = Ack(now, self.c.target)
            result = self.c.tick(now + (.2 if fault == 'period' else 0),
                                 {'stale': Pad(now-.2), 'missing': None,
                                  'nan': Pad(now, y=float('nan'))}.get(fault, pad),
                                 None if fault == 'ack' else ack, focused=fault != 'focus')
            self.assertEqual(result.state, State.STOPPED)
            self.assertIsNone(self.c.tick(now, pad, ack).target)

    def test_standby_after_output_cannot_rearm(self):
        self.arm()
        self.tick()
        now = self.n * PERIOD
        result = self.c.tick(now, Pad(now, lb=True), Ack(now, (0, 0)))
        self.assertEqual(result.state, State.STOPPED)

    def test_held_down_does_not_trigger_after_centering(self):
        self.arm()
        self.tick(x=.5, down=True)
        self.assertEqual(self.tick(down=True).state, State.ACTIVE)

    def test_bare_axis_stops_at_soft_limit(self):
        self.c = Controller([89, 91], loaded=False)
        self.arm()
        for _ in range(250):
            result = self.tick(x=1.)
            self.assertTrue(all(1400 <= p <= 1600 for p in result.target))
        self.assertEqual(result.reason, "soft limit")
        before = self.c.xy.copy()
        self.tick(x=-1.)
        self.assertLess(self.c.xy[0], before[0])
