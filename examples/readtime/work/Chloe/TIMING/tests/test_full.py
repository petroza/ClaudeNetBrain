import contextlib
import io
import os
import tempfile
import unittest

from readtime.cli import main


class Full(unittest.TestCase):
    def test_whole_tool(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.txt")
            with open(p, "w", encoding="utf-8") as f:
                f.write("Good evening. [pause] " + "word " * 148)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main([p]), 0)
            self.assertEqual(out.getvalue().strip(), "150 words, 01:00")
