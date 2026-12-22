import contextlib
import io
import unittest
from unittest import mock

from readtime import cli


class Cli(unittest.TestCase):
    def test_missing_file(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["no-such-file.txt"]), 2)

    def test_output(self):
        out = io.StringIO()
        with mock.patch.object(cli, "count_words", return_value=300), \
             mock.patch.object(cli, "seconds", return_value=120), \
             mock.patch.object(cli, "clock", return_value="02:00"), \
             mock.patch("builtins.open", mock.mock_open(read_data="x")), \
             contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["script.txt"]), 0)
        self.assertEqual(out.getvalue().strip(), "300 words, 02:00")
