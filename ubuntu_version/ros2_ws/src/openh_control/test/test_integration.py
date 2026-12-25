"""Wall-clock integration: real control and USB worker, simulated endpoints."""
import time
import unittest

import numpy as np

from openh_control.controller import Controller, PERIOD
from openh_control.control_node import ControlLoop
from openh_control.state_machine import State
from openh_control.transport import UsbTransport
from test_joy import joy
from test_transport import Peer


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.peer = Peer()
        self.c = Controller((89., 91.), loaded=True)
        self.link = UsbTransport(self.c.limits, opener=lambda _: self.peer)
        self.loop = ControlLoop(self.c, self.link)
        self.link.start()
        self.addCleanup(self.shutdown)
        self.assertTrue(self.peer.idle.wait(2))
        self.next_tick = time.monotonic()
        self.next_input = 0
        self.previous = None

    def shutdown(self):
        self.link.stop()
        self.link.join(2)
        self.assertFalse(self.link.is_alive())

    def step(self, lb=True, x=0., down=False, *, silent=False):
        time.sleep(max(0, self.next_tick - time.monotonic()))
        now = time.monotonic()
        self.next_tick += PERIOD
        buttons = (lb, x, down)
        if not silent and (buttons != self.previous or now >= self.next_input):
            ms = time.monotonic_ns() // 1_000_000
            self.loop.receive(joy(ms, x=x, lb=lb, down=down), ms*1_000_000, now)
            self.next_input = now + .05
            self.previous = buttons
        return self.loop.tick()

    def until(self, state, timeout=1., **inputs):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            cmd = self.step(**inputs)
            if cmd and cmd.state == state:
                return cmd
            if cmd and cmd.state == State.STOPPED:
                self.fail(cmd.reason)
        self.fail(f"waiting for {state}, last command {cmd}")

    def arm_and_move(self):
        self.until(State.CONFIRM, lb=False)
        self.until(State.RELEASE, timeout=3.)
        self.until(State.READY, lb=False)
        self.assertTrue(all(tag in (b"CFG?", b"IDL?") for tag, _, _ in self.peer.frames))
        self.until(State.ACTIVE)
        for _ in range(16):
            self.assertEqual(self.step(x=-.8).state, State.ACTIVE)
        self.assertGreater(self.c.xy[0], self.c.home[0])
        self.assertNotEqual(self.link.ack.pulses, (1500, 1500))

    def test_motion_pause_home_and_loss_of_joy(self):
        self.arm_and_move()
        target = self.c.target
        for _ in range(6):
            cmd = self.step(lb=False)
            self.assertEqual((cmd.state, cmd.target), (State.PAUSED, target))
        self.until(State.ACTIVE)
        self.until(State.RETURNING, down=True)
        self.until(State.ACTIVE, timeout=2.)
        np.testing.assert_array_equal(self.c.xy, self.c.home)
        self.assertEqual(self.link.ack.pulses, (1500, 1500))
        cmd = self.until(State.STOPPED, silent=True)
        self.assertIn("input", cmd.reason)
        self.link.join(1)
        self.assertTrue(self.link.stop_confirmed)
        self.assertTrue(self.peer.closed)
        self.assertEqual(self.peer.frames[-1][0], b"STP?")
        self.assertEqual(self.step().state, State.STOPPED)
        output = [v[:2] for tag, v, _ in self.peer.frames if tag in (b"ARM?", b"PWM?")]
        self.assertEqual(output[0], (1500, 1500))
        self.assertTrue(np.all(np.abs(np.diff(output, axis=0)) <= 1))

    def test_lost_usb_during_motion(self):
        self.arm_and_move()
        self.peer.fail = "disconnect"
        self.until(State.STOPPED, x=-.8)
        self.link.join(1)
        self.assertTrue(self.peer.closed)
        self.assertFalse(self.link.stop_confirmed)
        self.assertEqual(self.peer.frames[-1][0], b"STP?")
        self.assertIsNone(self.link.ack)
