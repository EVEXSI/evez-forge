"""Forge's own acceptance tests: the factory must prove itself before it ships."""
from __future__ import annotations

import datetime as _dt
import importlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from evez_forge import cli, core
from evez_forge.core import Spec


def _seed_spec(tmp: Path) -> Spec:
    return Spec(
        name=f"unit-{_dt.datetime.now(_dt.UTC):%H%M%S%f}",
        label="Unit Fixture",
        tagline="Deterministic fixture for the forge.",
        commands=[{"name": "run", "help": "Run.", "output": "Unit Fixture: standing by."}],
    )


class TestSpec(unittest.TestCase):
    def test_roundtrip_and_digest_stability(self):
        s = Spec(name="x", label="X", tagline="t")
        with tempfile.TemporaryDirectory() as td:
            p = s.save(Path(td) / "s.json")
            s2 = Spec.load(p)
        self.assertEqual(s.digest(), s2.digest())
        self.assertEqual(s.to_json(), s2.to_json())


class TestBuild(unittest.TestCase):
    def test_build_passes_generated_tests(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            s = _seed_spec(tmp)
            sp = s.save(tmp / "spec.json")
            rep = core.build(sp, tmp / "out")
            self.assertEqual(rep["self_test"], "PASS", rep["test_output"])
            prod = Path(rep["product"])
            for f in ("pyproject.toml", "LICENSE", "README.md", "SPEC.json", "tests/test_cli.py"):
                self.assertTrue((prod / f).exists(), f)
            # generated CLI answers its own promise (import as a real package)
            import sys
            sys.path.insert(0, str(prod))
            try:
                m = importlib.import_module(f"{core.pkgify(s.name)}.cli")
            finally:
                sys.path.remove(str(prod))
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = m.main(["run"])
            self.assertEqual(rc, 0)
            self.assertIn("standing by", buf.getvalue())

    def test_ship_tags_locally(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            s = _seed_spec(tmp)
            sp = s.save(tmp / "spec.json")
            rep = core.build(sp, tmp / "out")
            sh = core.ship(Path(rep["product"]))
            self.assertTrue(all(step["ok"] for step in sh["log"]), sh)
            self.assertTrue(sh["tag"].startswith("v"))


class TestSellCodeUpdate(unittest.TestCase):
    def test_sell_generates_surface(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            s = _seed_spec(tmp)
            sp = s.save(tmp / "spec.json")
            rep = core.sell(sp, tmp / "prod")
            html = Path(rep["landing"]).read_text()
            self.assertIn(s.label, html)
            self.assertIn("Foundry", html)
            self.assertIn("TARGET_STOREFRONT_URL", html)

    def test_code_variants(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            s = _seed_spec(tmp)
            sp = s.save(tmp / "spec.json")
            vs = core.code(sp, tmp / "variants")
            self.assertEqual(len(vs), 3)
            self.assertTrue(all(Path(v["spec"]).exists() for v in vs))

    def test_update_unknown_is_honest(self):
        r = core.check_updates("evez-forge-does-not-exist-xyz")
        self.assertEqual(r["status"], "unknown")


class TestSelftest(unittest.TestCase):
    def test_full_loop(self):
        with tempfile.TemporaryDirectory() as td:
            rep = core.selftest(Path(td) / "sb")
            self.assertTrue(rep["loop_complete"], json.dumps(rep, indent=2))


class TestCli(unittest.TestCase):
    def test_cli_build_via_entry(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            s = _seed_spec(tmp)
            sp = s.save(tmp / "spec.json")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli.main(["build", str(sp), "--out", str(tmp / "o")])
            self.assertEqual(rc, 0)
            self.assertIn("PASS", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
