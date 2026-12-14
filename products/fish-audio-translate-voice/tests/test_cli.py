"""Generated acceptance tests — the product must pass its own promises."""
import io, unittest
from contextlib import redirect_stdout

from fishaudiotranslatevoice.cli import COMMANDS, main


class TestProduct(unittest.TestCase):
    def test_every_promised_command_runs(self):
        for cmd in COMMANDS:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main([cmd["name"]])
            self.assertEqual(rc, 0, cmd["name"])
            self.assertIn(cmd["output"], buf.getvalue(), cmd["name"])

    def test_promises_are_nonempty(self):
        self.assertTrue(COMMANDS)
        for cmd in COMMANDS:
            self.assertTrue(cmd["output"].strip())


if __name__ == "__main__":
    unittest.main()
