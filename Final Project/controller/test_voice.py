"""Checks for voice.py's decisions, no audio needed: python -m unittest test_voice"""
import unittest

from voice import END_PAUSE, WAIT_FOR_SPEECH, Endpointer, line_of, loudness, score_of, scoring_messages

STEP = 0.05


def run(ends, levels):
    """Feed loudness readings; return the first final state and when it came."""
    for k, db in enumerate(levels):
        state = ends.feed(db, STEP)
        if state in ('done', 'silent'):
            return state, (k + 1) * STEP
    return state, None


class EndpointerTest(unittest.TestCase):
    def test_answer_ends_after_a_pause(self):
        quiet, loud = -55, -30
        levels = [quiet] * 10 + [loud] * 30 + [quiet] * 40
        state, at = run(Endpointer(noise_db=-53), levels)
        self.assertEqual(state, 'done')
        self.assertAlmostEqual(at, (40 * STEP) + END_PAUSE, delta=STEP * 1.5)

    def test_short_pause_inside_an_answer_does_not_end_it(self):
        levels = [-30] * 20 + [-55] * 8 + [-30] * 20 + [-55] * 40
        state, at = run(Endpointer(-53), levels)
        self.assertEqual(state, 'done')
        self.assertGreater(at, 48 * STEP)

    def test_nobody_talks(self):
        state, at = run(Endpointer(-53), [-55] * 200)
        self.assertEqual(state, 'silent')
        self.assertAlmostEqual(at, WAIT_FOR_SPEECH, delta=STEP * 1.5)

    def test_a_single_click_is_not_speech(self):
        levels = ([-55] * 10 + [-20]) * 20
        self.assertEqual(run(Endpointer(-53), levels)[0], 'silent')

    def test_noisy_room_raises_the_bar(self):
        # a room at -40 dBFS: talking at -35 is not clearly above it, at -25 it is
        self.assertEqual(run(Endpointer(-40), [-35] * 200)[0], 'silent')
        self.assertEqual(run(Endpointer(-40), [-25] * 20 + [-40] * 40)[0], 'done')


class QwenRepliesTest(unittest.TestCase):
    def test_score(self):
        self.assertEqual(score_of('4'), 4)
        self.assertEqual(score_of(' 5\n'), 5)
        self.assertEqual(score_of('Score: 2'), 2)
        self.assertIsNone(score_of('great'))
        self.assertIsNone(score_of('9'))

    def test_line(self):
        self.assertEqual(line_of('"Thanks, I needed that."'), 'Thanks, I needed that.')
        self.assertEqual(line_of('\n  Rude.  \nExtra rambling'), 'Rude.')
        self.assertEqual(len(line_of('word ' * 100)), 140)
        self.assertIsNone(line_of('  "" '))
        self.assertEqual(line_of('Ugh, fine \U0001f61e'), 'Ugh, fine')
        self.assertEqual(line_of('Café time, isn’t it?'), 'Café time, isn’t it?')

    def test_scoring_chat(self):
        examples = [('Love it.', 5, 'Yay'), ("It's a job.", 3, 'Ok'), ('Go away.', 1, 'Wow')]
        m = scoring_messages('Like the city?', 'Shut up.', examples)
        self.assertEqual(m[0]['role'], 'system')
        self.assertEqual(len(m), 1 + 2 * 3 + 1)
        self.assertEqual(sorted(x['content'] for x in m[2:7:2]), ['1', '3', '5'])
        self.assertIn('Shut up.', m[-1]['content'])
        self.assertEqual(m[-1]['role'], 'user')


class LoudnessTest(unittest.TestCase):
    def test_levels(self):
        self.assertAlmostEqual(loudness([32767, -32767] * 10), 0, delta=0.01)
        self.assertLess(loudness([0] * 10), -80)
        self.assertEqual(loudness([]), -100.0)


if __name__ == '__main__':
    unittest.main()
