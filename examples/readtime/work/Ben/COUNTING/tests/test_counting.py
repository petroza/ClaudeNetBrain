import unittest

from readtime.counting import count_words


class Counting(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(count_words("Good evening, here is the news."), 6)

    def test_directions_are_skipped(self):
        self.assertEqual(count_words("Hello [look at camera two] world"), 2)

    def test_apostrophes_and_hyphens(self):
        self.assertEqual(count_words("It's a well-known fact"), 4)

    def test_empty(self):
        self.assertEqual(count_words(""), 0)
