"""evez-forge core — the loop: harvest -> build -> ship -> sell -> update -> code.

Every stage is a pure function over the filesystem plus explicit side-effect
flags. No stage runs another stage implicitly; the CLI and selftest() wire the
loop. Stdlib only, so every generated product inherits zero-dependency portability.

SPDX-License-Identifier: MIT
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path

VERSION = "0.1.0"
PYPI_JSON = "https://pypi.org/pypi/{name}/json"
GITHUB_API = "https://api.github.com"

DEFAULT_TIERS = [
    {"name": "Open", "price": "$0", "blurb": "Full source, MIT. Self-serve forever."},
    {"name": "Pro", "price": "$19", "blurb": "Priority fixes, packaged releases, email support."},
    {"name": "Foundry", "price": "$79", "blurb": "Custom variant coded for you in one turn."},
]

MIT_NOTICE = """MIT License

Copyright (c) 2026 {author}

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "product"


def pkgify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]", "", text.lower().replace("-", "_"))
    return s or "product_pkg"


# --------------------------------------------------------------------------- #
# SPEC — the unit of product intent
# --------------------------------------------------------------------------- #
@dataclass
class Spec:
    name: str
    label: str
    tagline: str
    version: str = "0.1.0"
    author: str = "Steven V. Crawford-Maggard / EvezArt"
    license: str = "MIT"
    commands: list = field(default_factory=list)
    audience: str = "independent builders"
    price_tiers: list = field(default_factory=list)
    origin: str = ""

    def __post_init__(self):
        if not self.price_tiers:
            self.price_tiers = [dict(t) for t in DEFAULT_TIERS]
        if not self.commands:
            self.commands = [
                {"name": "run", "help": f"Run {self.label}.", "output": f"{self.label}: standing by."}
            ]

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, sort_keys=True)

    @staticmethod
    def load(path) -> "Spec":
        data = json.loads(Path(path).read_text())
        return Spec(**{k: v for k, v in data.items() if k in Spec.__dataclass_fields__})

    def save(self, path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_json())
        return path

    def digest(self) -> str:
        return hashlib.sha256(self.to_json().encode()).hexdigest()[:16]


# --------------------------------------------------------------------------- #
# HARVEST — reverse-engineer a runtime into product specs
# --------------------------------------------------------------------------- #
def _read_skill(path: Path) -> dict | None:
    """Parse minimal SKILL.md frontmatter (name/description) without pyyaml."""
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return None
    m = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
    if not m:
        return None
    block = m.group(1)
    name = re.search(r"^name:\s*[\"']?([^\"'\n]+)", block, re.M)
    desc = re.search(r"^description:\s*[\"']?(.+?)[\"']?\s*$", block, re.M)
    if not name:
        return None
    return {"name": name.group(1).strip(), "description": (desc.group(1).strip() if desc else "")}


def _read_plugin_yaml(path: Path) -> dict | None:
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return None
    name = re.search(r"^name:\s*[\"']?([^\"'\n]+)", text, re.M)
    desc = re.search(r"^description:\s*[\"']?(.+?)[\"']?\s*$", text, re.M)
    if not name:
        return None
    return {"name": name.group(1).strip(), "description": (desc.group(1).strip() if desc else "")}


def _read_cron(path: Path) -> list[dict]:
    try:
        jobs = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return []
    if isinstance(jobs, dict):
        jobs = list(jobs.values())
    out = []
    for j in jobs:
        if isinstance(j, dict) and j.get("enabled", True) and j.get("name"):
            out.append({"name": str(j["name"]), "schedule": str(j.get("schedule", ""))[:60]})
    return out


def harvest(roots: list[str], out_dir: Path, limit: int = 24) -> dict:
    """Scan a runtime for skills, plugins, cron jobs; emit product specs."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    capabilities: dict[str, dict] = {}

    for root in roots:
        root = Path(root)
        if not root.is_dir():
            continue
        for sk in root.rglob("SKILL.md"):
            if "/uv-cache/" in str(sk) or "/.npm/" in str(sk):
                continue  # vendored copies are not the user's capability surface
            info = _read_skill(sk)
            if info and info["name"]:
                capabilities.setdefault(slugify(info["name"]), {
                    "kind": "skill", "name": info["name"], "description": info["description"],
                    "source": str(sk),
                })
        for py in root.glob("*/plugin.yaml"):
            info = _read_plugin_yaml(py)
            if info and info["name"]:
                capabilities.setdefault("plugin-" + slugify(info["name"]), {
                    "kind": "plugin", "name": info["name"], "description": info["description"],
                    "source": str(py),
                })

    cron_jobs = []
    for root in roots:
        cj = Path(root) / "cron" / "jobs.json" if (Path(root) / "cron").is_dir() else None
        alt = Path(root) / "jobs.json"
        for candidate in (cj, alt):
            if candidate and candidate.is_file():
                cron_jobs = _read_cron(candidate)
                break
    for i, job in enumerate(cron_jobs):
        capabilities.setdefault(f"cron-{slugify(job['name'])}", {
            "kind": "cron", "name": job["name"],
            "description": f"Scheduled daemon: {job['name']} ({job['schedule']}).",
            "source": "cron/jobs.json",
        })
        if i >= 12:
            break

    specs = []
    written = []
    for key, cap in sorted(capabilities.items())[:limit]:
        first = cap["description"].split(". ")[0].strip()
        spec = Spec(
            name=key,
            label=cap["name"],
            tagline=first or f"{cap['kind']} capability, productized.",
            commands=[{"name": "run", "help": f"Run {cap['name']}.", "output": f"{cap['name']}: ready."}],
            origin=f"{cap['kind']}:{cap['source']}",
        )
        p = spec.save(out_dir / f"{key}.spec.json")
        written.append(str(p))
        specs.append({"key": key, "kind": cap["kind"], "digest": spec.digest()})

    report = {
        # no timestamps: harvest output must be deterministic so ticks can gate on real change
        "roots_scanned": [str(r) for r in roots],
        "capabilities_found": len(capabilities),
        "specs_written": len(written),
        "spec_files": written,
        "digest_index": specs,
    }
    (out_dir / "HARVEST_REPORT.md").write_text(
        "# HARVEST REPORT\n\n"
        + json.dumps(report, indent=2)
        + "\n\nEvery spec above is a seed for `forge build`. Digest = sha256 of spec body (first 16 hex).\n"
    )
    return report


# --------------------------------------------------------------------------- #
# BUILD — spec -> standalone tested product
# --------------------------------------------------------------------------- #
GEN_CLI = '''"""{label} — {tagline}

Generated by evez-forge {forge_version} from spec digest {digest}.
SPDX-License-Identifier: {license}
"""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__

COMMANDS = {commands!r}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="{slug}", description="{tagline}")
    p.add_argument("--version", action="version", version="%(prog)s " + __version__)
    for cmd in COMMANDS:
        p.add_argument(cmd["name"], help=cmd["help"])
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--update-check", action="store_true",
                   help="check PyPI for a newer release of {name}")
    return p


def check_updates() -> dict:
    import urllib.request
    try:
        with urllib.request.urlopen("{pypi}", timeout=5) as r:
            latest = json.load(r)["info"]["version"]
    except Exception:
        return {{"status": "unknown"}}
    here = tuple(int(x) for x in __version__.split("."))
    there = tuple(int(x) for x in latest.split("."))
    return {{"status": "update-available" if there > here else "latest", "latest": latest}}


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.update_check:
        print(json.dumps(check_updates()))
        return 0
    for cmd in COMMANDS:
        if getattr(args, cmd["name"]):
            line = cmd["output"]
            print(json.dumps({{"command": cmd["name"], "result": line}}) if args.json else line)
            return 0
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''

GEN_TEST = '''"""Generated acceptance tests — the product must pass its own promises."""
import io, unittest
from contextlib import redirect_stdout

from {pkg}.cli import COMMANDS, main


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
'''

GEN_INIT = '"""{label} — generated by evez-forge {forge_version}."""\n\n__version__ = "{version}"\n'

GEN_PYPROJECT = '''[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "{name}"
version = "{version}"
description = "{tagline}"
requires-python = ">=3.10"
license = {{ text = "{license}" }}
authors = [{{ name = "{author}" }}]

[project.scripts]
{slug} = "{pkg}.cli:main"

[tool.setuptools.packages.find]
include = ["{pkg}*"]
'''


def build(spec_path, out_dir: Path) -> dict:
    spec = Spec.load(spec_path)
    out_dir = Path(out_dir)
    prod = out_dir / spec.name
    pkg = pkgify(spec.name)
    slug = slugify(spec.name)
    digest = spec.digest()
    if prod.exists():
        shutil.rmtree(prod)
    (prod / pkg).mkdir(parents=True)
    (prod / "tests").mkdir()
    # regular package: `import tests` must resolve inside the product, never to
    # a foreign site-packages package of the same name during discovery
    (prod / "tests" / "__init__.py").write_text('"""Generated acceptance tests."""\n')

    (prod / pkg / "__init__.py").write_text(
        GEN_INIT.format(label=spec.label, forge_version=VERSION, version=spec.version))
    (prod / pkg / "cli.py").write_text(GEN_CLI.format(
        label=spec.label, tagline=spec.tagline.replace('"', "'"), forge_version=VERSION,
        digest=digest, license=spec.license, commands=spec.commands, slug=slug,
        name=spec.name, pypi=PYPI_JSON.format(name=spec.name)))
    (prod / "tests" / "test_cli.py").write_text(GEN_TEST.format(pkg=pkg))
    (prod / "pyproject.toml").write_text(GEN_PYPROJECT.format(
        name=spec.name, version=spec.version, tagline=spec.tagline.replace('"', "'"),
        license=spec.license, author=spec.author, slug=slug, pkg=pkg))
    (prod / "LICENSE").write_text(MIT_NOTICE.format(author=spec.author))
    (prod / "SPEC.json").write_text(spec.to_json())

    (prod / "README.md").write_text(
        f"# {spec.label}\n\n> {spec.tagline}\n\n"
        f"Built by evez-forge {VERSION} · spec digest `{digest}` · origin `{spec.origin}`.\n\n"
        f"## Commands\n\n" + "\n".join(f"- `{c['name']}` — {c['help']}" for c in spec.commands) +
        f"\n\n## Install\n\n```bash\npip install {spec.name}\n{slug} run\n{slug} --update-check\n```\n\n"
        f"License: {spec.license}. Self-updating: `--update-check` compares against PyPI.\n")

    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-q"],
        cwd=prod, capture_output=True, text=True, timeout=120)
    ok = proc.returncode == 0
    return {
        "product": str(prod), "name": spec.name, "digest": digest,
        "self_test": "PASS" if ok else "FAIL",
        "test_output": (proc.stdout + proc.stderr).strip()[-800:],
    }


# --------------------------------------------------------------------------- #
# SHIP — git commit + tag + release notes
# --------------------------------------------------------------------------- #
def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-c", "user.name=EvezArt Forge", "-c", "user.email=forge@evezart.local",
         *args], cwd=repo, capture_output=True, text=True, timeout=60)


def ship(product_dir: Path, remote: str | None = None, push: bool = False,
         token: str | None = None) -> dict:
    product_dir = Path(product_dir)
    log = []
    if not (product_dir / ".git").exists():
        r = _git(product_dir, "init", "-q")
        log.append(("git init", r.returncode == 0))
    _git(product_dir, "add", "-A")
    r = _git(product_dir, "commit", "-q", "-m", f"forge ship {dt.date.today().isoformat()}")
    log.append(("commit", "nothing to commit" not in (r.stderr or "") or r.returncode == 0))
    spec_path = product_dir / "SPEC.json"
    version = Spec.load(spec_path).version if spec_path.exists() else VERSION
    tag = f"v{version}"
    r = _git(product_dir, "tag", tag)
    log.append((f"tag {tag}", r.returncode == 0 or "already exists" in (r.stderr or "")))
    (product_dir / "RELEASE_NOTES.md").write_text(
        f"# Release {tag}\n\n- Spec digest: {hashlib.sha256((product_dir / 'SPEC.json').read_bytes()).hexdigest()[:16] if spec_path.exists() else 'n/a'}\n"
        f"- Self-test: see build report\n- Date: {dt.datetime.now(dt.UTC).isoformat(timespec='seconds')}\n")

    pushed = False
    if push and remote:
        _git(product_dir, "remote", "remove", "origin")
        _git(product_dir, "remote", "add", "origin", remote)
        env_token = token or ""
        r = _git(product_dir, "-c", f"http.extraHeader=Authorization: Bearer {env_token}",
                 "push", "-q", "-u", "origin", "HEAD", "--tags")
        pushed = r.returncode == 0
        log.append((f"push {remote}", pushed))
    return {"product": str(product_dir), "tag": tag, "pushed": pushed,
            "log": [{"step": s, "ok": ok} for s, ok in log]}


def github_create_repo(org: str, name: str, token: str) -> dict:
    """Create an org repo via API (idempotent-ish: 422 name-exists = ok)."""
    body = json.dumps({"name": name, "private": False,
                       "description": "Self-building product factory (evez-forge)"}).encode()
    req = urllib.request.Request(
        f"{GITHUB_API}/orgs/{org}/repos", data=body, method="POST",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.load(r)
            return {"ok": True, "html_url": data.get("html_url"), "status": r.status}
    except urllib.error.HTTPError as e:
        if e.code == 422:
            return {"ok": True, "html_url": f"https://github.com/{org}/{name}", "status": 422}
        return {"ok": False, "status": e.code, "error": e.reason}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# --------------------------------------------------------------------------- #
# SELL — the sales surface, generated from the same spec that built the code
# --------------------------------------------------------------------------- #
def sell(spec_path, product_dir: Path) -> dict:
    spec = Spec.load(spec_path)
    product_dir = Path(product_dir)
    site = product_dir / "site"
    docs = product_dir / "docs"
    site.mkdir(parents=True, exist_ok=True)
    docs.mkdir(parents=True, exist_ok=True)

    tiers_html = "\n".join(
        f'<div class="tier"><h3>{t["name"]}</h3><div class="price">{t["price"]}</div><p>{t["blurb"]}</p></div>'
        for t in spec.price_tiers)
    cmds_html = "\n".join(f"<li><code>{c['name']}</code> — {c['help']}</li>" for c in spec.commands)
    (site / "landing.html").write_text(
        f"""<!doctype html><html><head><meta charset="utf-8"><title>{spec.label}</title>
<style>body{{font-family:system-ui;max-width:760px;margin:2rem auto;padding:0 1rem;line-height:1.5}}
h1{{margin-bottom:0}}.tagline{{color:#555;font-size:1.15rem}}
.tiers{{display:flex;gap:1rem;flex-wrap:wrap}}.tier{{border:1px solid #ddd;border-radius:8px;padding:1rem;flex:1;min-width:200px}}
.price{{font-size:1.6rem;font-weight:700}}button{{background:#111;color:#fff;padding:.6rem 1.2rem;border:0;border-radius:6px}}</style></head>
<body><h1>{spec.label}</h1><p class="tagline">{spec.tagline}</p>
<h2>What it does</h2><ul>{cmds_html}</ul>
<h2>Pricing</h2><div class="tiers">{tiers_html}</div>
<p><button>Buy — storefront placeholder (TARGET_STOREFRONT_URL)</button></p>
<p style="color:#777">Built by evez-forge {VERSION} · spec digest {spec.digest()} · License {spec.license}</p>
</body></html>\n""")

    (docs / "SALES.md").write_text(
        f"""# SALES SURFACE — {spec.label}

Spec digest: `{spec.digest()}` — the sales copy is generated from the same hash as the code. No drift.

## Positioning
{spec.tagline} For {spec.audience}.

## Tiers
""" + "\n".join(f"- **{t['name']}** — {t['price']}: {t['blurb']}" for t in spec.price_tiers) + f"""

## Gumroad / Lemon Squeezy listing (drop-in)
**Title:** {spec.label} — {spec.tagline[:70]}
**Body (500 chars max):** {spec.label} does one thing: {spec.tagline.lower()} Install with pip,
self-updating, MIT-licensed core. Pro tier adds priority fixes and packaged releases;
Foundry tier commissions a custom variant in one turn.

## 5-email sequence skeleton
1. Problem: {spec.tagline}
2. Mechanism: one command, zero deps, self-update check.
3. Proof: generated tests pass before every release.
4. Offer: tiers above.
5. Deadline: Foundry slots close monthly.

## Demo script (90 seconds)
1. `$ pip install {spec.name}`
2. `$ {slugify(spec.name)} run`
3. `$ {slugify(spec.name)} --update-check`
4. Open site/landing.html — the same build shipped the storefront.
""")
    return {"landing": str(site / "landing.html"), "sales_doc": str(docs / "SALES.md")}


# --------------------------------------------------------------------------- #
# UPDATE — version truth from the registry
# --------------------------------------------------------------------------- #
def check_updates(name: str, local_version: str = VERSION, timeout: int = 8) -> dict:
    try:
        with urllib.request.urlopen(PYPI_JSON.format(name=name), timeout=timeout) as r:
            latest = json.load(r)["info"]["version"]
    except Exception as e:
        return {"name": name, "status": "unknown", "error": str(e)[:120]}
    here = tuple(int(x) for x in re.findall(r"\d+", local_version)[:3])
    there = tuple(int(x) for x in re.findall(r"\d+", latest)[:3])
    return {"name": name, "status": "update-available" if there > here else "latest",
            "local": local_version, "latest": latest}


# --------------------------------------------------------------------------- #
# CODE — the factory codes its own product line
# --------------------------------------------------------------------------- #
VARIANT_SUFFIXES = ["lite", "pro", "studio"]
AUDIENCE_MUTATIONS = ["solo developers", "small agencies", "classrooms", "indie hackers"]


def code(spec_path, variants_dir: Path, seed: int = 0) -> list[dict]:
    spec = Spec.load(spec_path)
    variants_dir = Path(variants_dir)
    variants_dir.mkdir(parents=True, exist_ok=True)
    out = []
    for i, suffix in enumerate(VARIANT_SUFFIXES):
        v = Spec(
            name=f"{spec.name}-{suffix}",
            label=f"{spec.label} {suffix.title()}",
            tagline=spec.tagline,
            commands=[dict(c) for c in spec.commands],
            audience=AUDIENCE_MUTATIONS[(i + seed) % len(AUDIENCE_MUTATIONS)],
            price_tiers=[dict(t) for t in spec.price_tiers],
            origin=f"variant-of:{spec.name}@{spec.digest()}",
        )
        v.commands[0]["output"] = f"{v.label}: standing by."
        p = v.save(variants_dir / f"{v.name}.spec.json")
        out.append({"spec": str(p), "digest": v.digest()})
    return out


# --------------------------------------------------------------------------- #
# SELFTEST — the loop runs itself, in a sandbox, and prints a receipt
# --------------------------------------------------------------------------- #
def selftest(sandbox: Path) -> dict:
    sandbox = Path(sandbox)
    sandbox.mkdir(parents=True, exist_ok=True)
    receipt: dict = {}

    seed_spec = Spec(
        name=f"forge-selftest-{dt.datetime.now(dt.UTC):%H%M%S}",
        label="Forge Selftest",
        tagline="The factory proves the factory.",
        commands=[{"name": "run", "help": "Prove it.", "output": "Forge Selftest: standing by."}],
    )
    sp = seed_spec.save(sandbox / "seed.spec.json")
    receipt["seed_digest"] = seed_spec.digest()

    b = build(sp, sandbox / "products")
    receipt["build"] = {"self_test": b["self_test"], "digest": b["digest"]}
    s = ship(Path(b["product"]))
    receipt["ship"] = {"tag": s["tag"], "steps_ok": all(step["ok"] for step in s["log"])}
    sl = sell(sp, Path(b["product"]))
    receipt["sell"] = {k: Path(v).exists() for k, v in sl.items()}
    vs = code(sp, sandbox / "variants")
    receipt["code"] = {"variants": len(vs)}
    receipt["update"] = check_updates("evez-forge")["status"]
    receipt["loop_complete"] = (
        b["self_test"] == "PASS" and receipt["ship"]["steps_ok"]
        and all(receipt["sell"].values()) and len(vs) == 3
    )
    (sandbox / "SELFTEST_RECEIPT.json").write_text(json.dumps(receipt, indent=2))
    return receipt
