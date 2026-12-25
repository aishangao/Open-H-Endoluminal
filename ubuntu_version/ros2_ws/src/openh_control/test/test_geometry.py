import unittest

import numpy as np

from openh_control import kinematics as k
from openh_control.workspace_limits import scan


class GeometryTest(unittest.TestCase):
    def test_installation(self):
        np.testing.assert_array_equal(k.drive.radii, [24, 24])
        np.testing.assert_array_equal(k.drive.lengths, [49, 49])
        self.assertEqual(k.LIMIT, 20)
        np.testing.assert_allclose(k.forward([89, 91]), [0, -0.471109615], atol=1e-8)

    def test_windows_reference(self):
        # Calculated Windows V5 references, not measurements.
        cases = [
            ([10, 0], [102.11104325083829, 104.93258735116427]),
            ([0, 10], [102.80536118372444, 77.19463881627556]),
            ([12, 16], [122.50972406210681, 82.11985214933091]),
        ]
        for xy, angles in cases:
            np.testing.assert_allclose(k.inverse(xy), angles, atol=1e-8, rtol=0)
            np.testing.assert_allclose(k.forward(angles), xy, atol=1e-7)

    def test_invalid_pose(self):
        for xy in ([20, 1], [np.nan, 0]):
            with self.assertRaises(ValueError):
                k.inverse(xy)
        with self.assertRaises(ValueError):
            k.forward([np.inf, 91])

    def test_soft_limits(self):
        geometry, allowed = scan(k.drive, np.zeros(2), np.array([1., 0.]),
                                 k.LIMIT, ((80, 98), (82, 100)))
        self.assertTrue(geometry[0] < allowed[0] < 0 < allowed[1] < geometry[1])

