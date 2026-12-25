from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import numpy as np

from openh_control.control_node import ControlLoop
from openh_control.controller import Ack, Controller
from openh_control.state_machine import State


def joy(ms, x=0., y=0., lb=False, down=False):
    sec, ns = divmod(ms * 1_000_000, 1_000_000_000)
    stamp = SimpleNamespace(sec=sec, nanosec=ns)
    buttons = [0] * 15
    buttons[9], buttons[12] = int(lb), int(down)
    return SimpleNamespace(header=SimpleNamespace(stamp=stamp),
                           axes=[x, y, .5, .2, 0., 0.], buttons=buttons)


class JoyTests(unittest.TestCase):
    def setUp(self):
        self.c = Controller((89, 91), loaded=True)
        self.loop = ControlLoop(self.c)

    def send(self, ms, **kwargs):
        self.loop.receive(joy(ms, **kwargs), ms * 1_000_000, ms / 1000)

    def tick(self, ms):
        return self.loop.tick(lambda: ms / 1000)

    def test_mapping_and_release(self):
        self.send(1000, x=-.4, y=.6, lb=True)
        pad = self.loop.joy.sample()
        self.assertEqual((pad.x, pad.y, pad.lb, pad.down), (.4, .6, True, False))
        self.send(1001)
        self.send(1002, lb=True)
        self.assertFalse(self.loop.joy.sample().lb)

    def test_20hz_repeat_50hz_motion_and_short_home_tap(self):
        self.assertIsNone(self.tick(980))
        for ms in range(1000, 3400, 10):
            if ms % 50 == 0:
                self.send(ms, lb=ms not in (1000, 3100), x=-1. if 3200 <= ms < 3300 else 0.)
            if ms % 20 == 0:
                cmd = self.tick(ms)
                if ms == 3180:
                    self.assertEqual(cmd.target, (1500, 1500))
        np.testing.assert_allclose(self.c.xy-self.c.home, [.2, 0], atol=1e-8)
        self.send(3391, lb=True, down=True)
        self.send(3395, lb=True)
        self.assertEqual(self.tick(3400).state, State.RETURNING)
        for ms in range(3420, 3560, 20):
            self.send(ms, lb=True)
            cmd = self.tick(ms)
        self.assertEqual(cmd.state, State.ACTIVE)
        self.assertEqual(cmd.target, (1500, 1500))

    def test_brief_stick_interrupt_between_return_ticks(self):
        self.c.session.state = State.RETURNING
        self.c.session.previous_lb = True
        self.c.target = (1505, 1505)
        self.send(3405, lb=True, x=-1.)
        self.send(3415, lb=True)
        cmd = self.tick(3420)
        self.assertEqual(cmd.state, State.PAUSED)
        self.assertEqual(cmd.target, (1505, 1505))

    def test_cached_input_expires_and_latches(self):
        self.send(1000)
        for ms in range(1000, 1140, 20):
            cmd = self.tick(ms)
        self.assertEqual(cmd.state, State.STOPPED)
        self.send(1140)
        self.assertEqual(self.tick(1140).state, State.STOPPED)

    def test_faults_stop_link(self):
        bad = joy(1000)
        bad.buttons = [0] * 12
        for msg in (bad, joy(1000, x=float("nan")), joy(800), joy(1001)):
            link = Mock()
            loop = ControlLoop(Controller([89, 91], loaded=False), link)
            loop.receive(msg, 10**9, 1.)
            link.stop.assert_called_once()
            link.submit.assert_not_called()

    def test_wait_for_usb_standby(self):
        link = Mock(ack=None)
        self.loop = ControlLoop(self.c, link)
        self.send(1000)
        self.assertIsNone(self.tick(1000))
        link.ack = Ack(1.01, (0, 0))
        cmd = self.tick(1020)
        self.assertEqual(cmd.state, State.CONFIRM)
        link.submit.assert_called_once_with(cmd, 1.02)
        link.is_alive.return_value = False
        self.assertEqual(self.tick(1040).state, State.STOPPED)
