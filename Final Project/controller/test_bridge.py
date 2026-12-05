"""Checks for the bridge's pure parts. Runs anywhere: python3 -m unittest test_bridge"""
import unittest

from bridge import HOLD, STEER_DEGREES, SWITCH_SECONDS, Switcher, TILT_DEAD, TILT_FORWARD, AcceptButton, DeclineButton, OneButton, tilt_angles, tilt_axis, to_axis


class AxisTest(unittest.TestCase):
    def test_centre_and_dead_zone_read_zero(self):
        self.assertEqual(to_axis(515, 515, False), 0.0)
        self.assertEqual(to_axis(540, 515, False), 0.0)

    def test_full_travel_reaches_one_both_ways(self):
        self.assertEqual(to_axis(1023, 515, False), 1.0)
        self.assertEqual(to_axis(0, 515, False), -1.0)
        self.assertEqual(to_axis(0, 515, True), 1.0)

    def test_halfway_is_about_half(self):
        self.assertAlmostEqual(to_axis(769, 515, False), 0.46, places=2)


class ButtonTest(unittest.TestCase):
    def test_tap_accepts(self):
        b = OneButton()
        self.assertEqual(b.update(True, 0.0), [])
        self.assertEqual(b.update(False, 0.2), [('accept', True), ('accept', False)])

    def test_hold_declines_then_holds_cancel_until_release(self):
        b = OneButton()
        b.update(True, 0.0)
        self.assertEqual(b.update(True, HOLD - 0.01), [])
        self.assertEqual(b.update(True, HOLD), [('decline', True), ('decline', False), ('cancel', True)])
        self.assertEqual(b.update(True, HOLD + 1), [])
        self.assertEqual(b.update(False, HOLD + 2), [('cancel', False)])
        self.assertEqual(b.update(True, 10.0), [], 'next press starts fresh')
        self.assertEqual(b.update(False, 10.1), [('accept', True), ('accept', False)])


class TwoButtonTest(unittest.TestCase):
    def test_accept_follows_the_button(self):
        b = AcceptButton()
        self.assertEqual(b.update(True, 0), [('accept', True)])
        self.assertEqual(b.update(True, 1), [])
        self.assertEqual(b.update(False, 2), [('accept', False)])

    def test_decline_declines_at_once_and_holds_cancel(self):
        b = DeclineButton()
        self.assertEqual(b.update(True, 0), [('decline', True), ('decline', False), ('cancel', True)])
        self.assertEqual(b.update(True, 3), [])
        self.assertEqual(b.update(False, 4), [('cancel', False)])


class TiltTest(unittest.TestCase):
    def test_flat_is_level(self):
        roll, pitch = tilt_angles((0, 0, 16384))
        self.assertAlmostEqual(roll, 0)
        self.assertAlmostEqual(pitch, 0)

    def test_right_side_down_rolls_right_and_far_edge_down_pitches_forward(self):
        # 30 degrees: gravity's 'up' reading leans away from the side that dips
        roll, pitch = tilt_angles((-8192, 0, 14189))
        self.assertAlmostEqual(roll, 30, places=0)
        self.assertAlmostEqual(pitch, 0, places=0)
        far_edge_down = (0, -8192 if TILT_FORWARD[0] == '+' else 8192, 14189)   # the sensor's forward axis dips
        roll, pitch = tilt_angles(far_edge_down)
        self.assertAlmostEqual(roll, 0, places=0)
        self.assertAlmostEqual(pitch, 30, places=0)

    def test_axis_has_dead_zone_and_tops_out(self):
        self.assertEqual(tilt_axis(TILT_DEAD - 1, STEER_DEGREES), 0)
        self.assertEqual(tilt_axis(-STEER_DEGREES - 10, STEER_DEGREES), -1)
        self.assertAlmostEqual(tilt_axis((STEER_DEGREES + TILT_DEAD) / 2, STEER_DEGREES), 0.5)


class SwitcherTest(unittest.TestCase):
    def test_swaps_after_driving_time_only(self):
        s = Switcher()
        self.assertFalse(s.tilt, 'starts on the joystick')
        self.assertFalse(s.update('boarding', 100, True), 'the clock stops while not driving')
        self.assertFalse(s.update('inRide', SWITCH_SECONDS[0] - 1, True))
        self.assertTrue(s.update('inRide', SWITCH_SECONDS[1], True))
        self.assertTrue(s.tilt)
        self.assertTrue(s.update('idle', SWITCH_SECONDS[1], True))
        self.assertFalse(s.tilt, 'and back again')

    def test_no_tilt_sensor_stays_on_joystick(self):
        s = Switcher()
        self.assertFalse(s.update('inRide', 1000, False))
        self.assertFalse(s.tilt)

    def test_start_screen_resets_to_joystick(self):
        s = Switcher()
        s.update('inRide', 1000, True)
        s.update('menu', 0.1, True)
        self.assertFalse(s.tilt)


if __name__ == '__main__':
    unittest.main()
