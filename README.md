# evez-forge — the self-building product factory

> Break a Hermes-class agent runtime into user-facing products that build, ship, sell, update, and code themselves.

evez-forge is the loop, as a tool:

```
harvest → build → ship → sell → update → code ─┐
   ↑                                            │
   └────────────── variants feed back ──────────┘
```

- **harvest** — reverse-engineers an agent runtime into *product specs*: parses skills
  (`SKILL.md` frontmatter), plugins (`plugin.yaml`), and enabled cron jobs, and emits one
  standalone-product spec per capability, each with a content digest.
- **build** — compiles a spec into a complete product: package, CLI, generated acceptance
  tests (unittest, stdlib-only), README, LICENSE, wheel-ready `pyproject.toml` — then runs
  the product's own tests and refuses to pass on FAIL.
- **ship** — git init/commit/tag + release notes. Push is explicit and opt-in.
- **sell** — generates the storefront from the same spec hash as the code: `site/landing.html`
  with pricing tiers, plus `docs/SALES.md` (listing copy, email sequence, demo script).
- **update** — checks PyPI for its own newer release; generated products inherit a
  `--update-check` subcommand. Honest `unknown` on any network failure.
- **code** — mutates a spec into a product line (`lite` / `pro` / `studio` variants,
  re-aimed audiences) with full provenance (`variant-of:<name>@<digest>`).

## Install

```bash
pip install evez-forge
forge selftest            # the factory proves the factory, in a sandbox
forge harvest             # point at a runtime, get product specs
forge build products/<name>.spec.json
forge ship products/<name> --remote https://github.com/YOU/<name>.git --push
forge sell products/<name>.spec.json --product-dir products/<name>
```

## Design rules

1. **One hash per product.** The spec digest is stamped into the code, the README, the
   landing page, and the sales doc. Sales copy and code cannot drift.
2. **A product is not built until it passes its own generated tests.**
3. **Zero dependencies.** Forge and everything it generates run on the stdlib.
4. **Nothing ships silently.** Push, publish, and pricing are explicit flags/placeholders.
5. **Provenance everywhere.** Every artifact records its spec digest and origin capability.

## Status

v0.1.0 — loop complete: 8/8 self tests, end-to-end selftest receipt green.

License: MIT. © 2026 Steven V. Crawford-Maggard / EvezArt.
