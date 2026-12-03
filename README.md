# Somacomarchy — an Omarchy plugin

The somacomarchy panel: one panel that manages the whole SoMaCoSF Omarchy plugin fleet — what exists, what is installed, what is behind — with one-tap install and update.

## Install

```bash
omarchy plugin add https://github.com/SoMaCoSF/omarchy-manager --enable
```

- **Plugin:** `somacomarchy.manager`
- **Version:** 0.1.0
- **Status:** built

QML rendering is unverified until a device install; the fleet probe, fetch, and install/update logic are covered by the test suite in `tests/`, run green from this repo. This panel bootstraps by the same `omarchy plugin add` as every other plugin it manages.

---

# Somacomarchy — the fleet manager panel

`somacomarchy.manager`: one panel that manages the whole
SoMaCoSF Omarchy plugin fleet — what exists, what is installed,
what is behind, and one-tap install/update for all of it.

## Where the fleet comes from

The fleet's source of truth is the monorepo manifest:
[SoMaCoSF/somacomarchy-plugins](https://github.com/SoMaCoSF/somacomarchy-plugins),
file `fleet.json` at the repo root — an array of
`{id, name, dir, version, canonicalRepo, status}`. The panel's
Refresh fetches that repo (clone, then pull) into the plugin's
state dir, and the fleet list is built from the manifest at
probe time. Nothing about the fleet is baked into the panel.

Until a real manifest has been fetched, the probe falls back to
a bundled seed (`fleet.seed.json`, seeded from the estate's
working trees) and the panel header says so. Install requires
the fetched copy: a seed can describe the fleet, but there is
nothing on the machine to install from until Refresh lands the
monorepo.

## Row states

Each row compares the fleet version against the installed
plugin's own `manifest.json`, in the fleet UPDATE contract's
vocabulary (SOM-DOC-11016), plus the one state a per-plugin
check never sees:

- **not installed** — Install is offered.
- **installed · current** — same version both sides.
- **installed · update available** — the fleet is newer; Update
  is offered (except canonical rows, below).
- **installed · ahead of fleet** — a local build; a fact, never
  an update offer.
- **unknown** — the state could not be read (an unreadable
  occupant manifest, unorderable versions), with the reason on
  the row.

## Install and update

One tap runs `bin/manager-install <id>`, end to end:

1. **check** — the fleet entry exists, the fleet copy's manifest
   id matches it, and the target id is not occupied by a
   different plugin (a collision is refused, never replaced —
   the same rule `omarchy plugin add` enforces).
2. **snapshot** — a replaced install is copied to the state
   dir's `backups/<id>/<timestamp>/`. Never inside
   `~/.config/omarchy/plugins`: the shell's catalog reads every
   `manifest.json` at that depth, so a backup there registers as
   a duplicate id and breaks plugin adds.
3. **copy** — the fleet copy lands at
   `~/.config/omarchy/plugins/<id>/`.
4. **enable** — `omarchy-shell shell rescanPlugins`, then
   `omarchy plugin enable <id>` — the same sequence
   `omarchy plugin add` runs after placing files (verified in
   the Omarchy source: add rescans after its move; enable calls
   the shell's `enablePlugin`, and its own error text prescribes
   rescanPlugins when the shell does not know the id yet).

Every attempt ends in exactly one verdict line, shown on the
row. After an install or update, the panel's **Restart shell**
control reloads the shell so the new QML loads (detached, 2s
delay, the fleet's plugin-update pattern).

Note: `omarchy plugin update` only updates git-managed
checkouts (it fetches inside the installed dir). A
manager-installed copy has no `.git`, so the manager's
copy-over-with-snapshot is its update path — that is why Update
here is a copy, not a delegation to the CLI.

## Canonical repos

Two plugins keep their own canonical repo (Tessera:
`SoMaCoSF/omarchy-tessera`; Remove Your Data:
`SoMaCoSF/omarchy-remove-your-data`). Their rows carry the note
on their face. A fresh install from the fleet copy is offered
like any other row, but once installed, the manager never
overwrites a canonical install with the fleet copy — that would
silently switch the plugin's source. When the fleet copy is
newer than the installed canonical build, the row states both
versions and points at the plugin's own panel for its update.
Unifying the fleet's sources is a founder call; this panel
reports, it does not migrate.

## Settings

Panel controls only, persisted by `bin/manager-state` in the
plugin's state dir (`~/.local/state/omarchy/somacomarchy-manager/`):

- `expanded` — the window's big shape.
- `refreshIntervalSec` — probe cadence (15–3600, default 60).

## Layout

- `manifest.json` — id `somacomarchy.manager`, kinds
  service+panel, keepLoaded.
- `Panel.qml` / `Probe.qml` / `Service.qml` — the surface.
- `bin/manager-probe` — one JSON status object: fleet source,
  rows, settings.
- `bin/manager-fetch` — clone/pull the monorepo; one JSON
  result.
- `bin/manager-install` — check → snapshot → copy → enable;
  one verdict line.
- `bin/manager-restart` — detached shell restart.
- `bin/manager-state` — the panel's settings store.
- `bin/managerlib.py` — the shared logic the bins (and the
  tests) run.
- `fleet.seed.json` — the bundled stand-in manifest.
- `tests/test_manager.py` — the suite (fake HOME, a real local
  git repo as the monorepo, fake omarchy verbs):
  `python3 -m unittest discover -s tests`.
