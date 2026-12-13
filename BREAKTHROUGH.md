# THE BREAKAWAY — reverse-engineering Hermes into a product line

*Decision record. Why evez-forge exists, what was extracted, and what ships next.*

## The thesis

A Hermes-class runtime is not one product. It is a **product compiler** that never
learned it was one. Its four primitives are directly extractable:

| Hermes primitive | What it actually is | Standalone product form |
|---|---|---|
| Skill (`SKILL.md` + references) | a declarative product spec: trigger, behavior, references | `forge` spec JSON → pip-installable CLI |
| Plugin (`plugin.yaml`) | a distributable extension with a version contract | PyPI package with `requires_hermes`-style gating |
| Cron job (`jobs.json`) | a self-updating daemon with a heartbeat + ledger | product update channel + receipt loop |
| Kanban pipeline | a self-CI: claim → work → verify → review | release pipeline per product |

The breakaway is not copying Hermes. It is **promoting each primitive into a product
a user can own** — no runtime required, stdlib only, MIT licensed.

## What v0.1.0 proves

1. **Harvest is real.** The extractor reads 187 skill files, plugin manifests, and the
   enabled cron registry, and emits spec JSON with digests. The runtime's capability
   surface becomes a product backlog in one command.
2. **The loop closes.** `forge selftest` runs harvest→build→ship→sell→code in a sandbox
   and exits with a receipt: build self-test PASS, tag created, landing page + sales doc
   on disk, 3 variants coded. `loop_complete: true`.
3. **Sales surface is generated, not authored.** The storefront derives from the same
   spec hash as the code. Marketing cannot drift from the product.
4. **Self-update is honest.** Every generated product carries `--update-check`; unknown
   is a first-class answer.

## The pipeline this unlocks (next versions)

- **v0.2 — the forge tick.** A weekly cron: harvest → diff digests against shipped
  products → rebuild changed → tag → regen sales surface → report. The product line
  maintains itself while Steven sleeps.
- **v0.3 — marketplace adapter.** `forge sell --store gumroad` emits a real listing
  payload (title, body, price, asset manifest) ready for manual paste. Human stays the
  merchant of record; the forge stays the manufacturer.
- **v0.4 — variant fitness.** `forge code` variants get download/install telemetry from
  GitHub releases API; the line is pruned by evidence, not vibes.
- **v0.5 — cross-compile.** Same spec → CLI product, MCP server, and Hermes plugin,
  from one source of truth.

## First product line (harvested from this runtime)

Harvest of `/opt/data` surfaces yields, among others: `pm-scanner` (Kalshi×NOAA edge
scanner), `canon-ledger` (hash-chained commit-reveal ritual ledger), `daw-agent`
(already shipped), `eigenforensics` (already shipped), `evez-spine` (already shipped).
The already-shipped three validate the pattern; the forge now industrializes it.

## Rules of engagement

- No credentials are read, printed, or committed. Push uses env-scoped headers only.
- Nothing deploys to external services on its own initiative; the merchant of record
  and the publish button are always human.
- Every release carries its spec digest so any artifact can be traced back to the
  capability that spawned it.
