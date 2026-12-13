"""forge — command line for the self-building product factory.

SPDX-License-Identifier: MIT
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, core

HERMES_ROOTS = ["/opt/data/.hermes", "/opt/data/plugins", "/opt/data/cron", str(Path.home() / ".hermes")]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="forge", description="evez-forge: harvest, build, ship, sell, update, code.")
    p.add_argument("--version", action="version", version="forge " + __version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    h = sub.add_parser("harvest", help="reverse-engineer a runtime into product specs")
    h.add_argument("--roots", nargs="*", default=HERMES_ROOTS)
    h.add_argument("--out", default="products")
    h.add_argument("--limit", type=int, default=24)

    b = sub.add_parser("build", help="spec -> standalone tested product")
    b.add_argument("spec")
    b.add_argument("--out", default="products")

    s = sub.add_parser("ship", help="git commit + tag + release notes (+ optional push)")
    s.add_argument("product_dir")
    s.add_argument("--remote")
    s.add_argument("--push", action="store_true")

    sl = sub.add_parser("sell", help="generate the sales surface from the spec")
    sl.add_argument("spec")
    sl.add_argument("--product-dir", required=True)

    u = sub.add_parser("update", help="check registry for a newer release")
    u.add_argument("--name", default="evez-forge")
    u.add_argument("--local-version", default=__version__)

    c = sub.add_parser("code", help="code new product variants from a spec")
    c.add_argument("spec")
    c.add_argument("--out", default="variants")
    c.add_argument("--seed", type=int, default=0)

    st = sub.add_parser("selftest", help="run the whole loop in a sandbox and print a receipt")
    st.add_argument("--sandbox", default="/tmp/forge-selftest")

    a = p.parse_args(argv)
    out: dict
    if a.cmd == "harvest":
        out = core.harvest(a.roots, Path(a.out), limit=a.limit)
    elif a.cmd == "build":
        out = core.build(a.spec, Path(a.out))
    elif a.cmd == "ship":
        out = core.ship(Path(a.product_dir), remote=a.remote, push=a.push)
    elif a.cmd == "sell":
        out = core.sell(a.spec, Path(a.product_dir))
    elif a.cmd == "update":
        out = core.check_updates(a.name, a.local_version)
    elif a.cmd == "code":
        out = {"variants": core.code(a.spec, Path(a.out), seed=a.seed)}
    elif a.cmd == "selftest":
        out = core.selftest(Path(a.sandbox))
    else:  # pragma: no cover
        p.error("unknown command")
    print(json.dumps(out, indent=2))
    return 0 if (not isinstance(out, dict) or out.get("build", {}).get("self_test", "PASS") != "FAIL") else 1


if __name__ == "__main__":
    sys.exit(main())
