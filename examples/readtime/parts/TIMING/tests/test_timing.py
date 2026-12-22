import unittest

from readtime.timing import clock, seconds


class Timing(unittest.TestCase):
    def test_minute(self):
        self.assertEqual(seconds(150), 60)

    def test_rounds_up(self):
        self.assertEqual(seconds(1), 1)

    def test_pace(self):
        self.assertEqual(seconds(100, wpm=100), 60)

    def test_bad_pace(self):
        with self.assertRaises(ValueError):
            seconds(10, wpm=0)

    def test_clock(self):
        self.assertEqual(clock(75), "01:15")
