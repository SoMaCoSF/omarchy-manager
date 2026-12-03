# Somacomarchy — an Omarchy plugin

The somacomarchy panel: one panel that manages the whole SoMaCoSF Omarchy plugin fleet — what exists, what is installed, what is behind — with one-tap install and update.

## Install

```bash
omarchy plugin add https://github.com/SoMaCoSF/omarchy-manager --enable
```

- **Plugin:** `somacomarchy.manager`
- **Version:** 0.1.1
- **Status:** built

QML rendering is unverified until a device install; the fleet probe, fetch, and install/update logic are covered by the test suite in `tests/`, run green from this repo. This panel bootstraps by the same `omarchy plugin add` as every other plugin it manages.

---
# Somacomarchy — the fleet manager panel

`somacomarchy.manager`: one panel that manages the whole
SoMaCoSF Omarchy plugin fleet — what exists, what is installed,
what is behind, and one-tap install/update for all of it.

## Where the fleet comes from

The fleet's index is the super repo:
[SoMaCoSF/somacomarchy-plugins](https://github.com/SoMaCoSF/somacomarchy-plugins),
file `fleet.json` at its root — an array of
`{id, name, version, status, repo, install, note?}`. The super
repo carries the index and a README, **no plugin code**: each
entry's `repo` is the plugin's OWN GitHub repo (one plugin per
repo, manifest at its root), and `install` is the equivalent
`omarchy plugin add <repo> --enable` command for anyone who
prefers the CLI. The panel's Refresh fetches the super repo
(clone, then pull) into the plugin's state dir and clones or
pulls every plugin's own repo beside it, so the fleet list and
every row state are read from local bytes at probe time.
Nothing about the fleet is baked into the panel.

Until a real index has been fetched, the probe falls back to
a bundled seed (`fleet.seed.json`, the shipped index's shape,
labeled as a seed on the panel) and Install stays off: a seed
can describe the fleet, but installs run from the fetched
index, verified against the clones.

## Row states — from bytes, not claims

Each row compares the **cloned repo's** `manifest.json` against
the **installed** plugin's `manifest.json`, in the fleet
UPDATE contract's vocabulary (SOM-DOC-11016), plus the states
a per-plugin check never sees. fleet.json's own version is a
claim the clone verifies — it never decides a state by itself:

- **not installed** — Install is offered.
- **installed · current** — same version in the repo and the
  install.
- **installed · update available** — the repo is newer; Update
  is offered.
- **installed · ahead of repo** — the install is newer than
  the repo (a branch build, a local tranche). A fact, never an
  update offer, and **never overwritten**: Update and Install
  both refuse rather than replace a newer local build.
- **unknown** — the state could not be read, with the reason
  on the row: an unreadable occupant manifest, unorderable
  versions, a clone whose manifest id disagrees with the fleet
  id, a fleet version claim the clone does not support, or a
  repo copy not fetched yet.
- **informational** — the entry has no repo (`repo: null`:
  Imbue Seat, Imbue Theme). The row shows the entry's note and
  offers no install control.

An entry's `note` — a branch route (Remove Your Data's imbued
build lives on `imbuement-first-class`), a version split
(Tessera's 0.12.0 local tranche) — rides on its row verbatim.

## Install and update

One tap runs `bin/manager-install <id>`, end to end:

1. **check** — the fleet entry exists and names a repo; the
   repo clone is refreshed; the clone's manifest id matches
   the fleet id; the fleet version claim agrees with the
   clone; the target id is not occupied by a different plugin
   (a collision is refused, never replaced — the same rule
   `omarchy plugin add` enforces); and the install is not
   ahead of the repo (the ahead refusal, above).
2. **snapshot** — a replaced install is copied to the state
   dir's `backups/<id>/<timestamp>/`. Never inside
   `~/.config/omarchy/plugins`: the shell's catalog reads every
   `manifest.json` at that depth, so a backup there registers
   as a duplicate id and breaks plugin adds.
3. **copy** — the clone's root (the plugin itself; `.git`
   stays behind) lands at `~/.config/omarchy/plugins/<id>/`.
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
- `bin/manager-fetch` — clone/pull the super-repo index, then
  every plugin's own repo; one JSON result.
- `bin/manager-install` — check → snapshot → copy → enable;
  one verdict line.
- `bin/manager-restart` — detached shell restart.
- `bin/manager-state` — the panel's settings store.
- `bin/managerlib.py` — the shared logic the bins (and the
  tests) run.
- `fleet.seed.json` — the bundled stand-in index (the shipped
  shape; labeled wherever it is served).
- `tests/test_manager.py` — the suite (fake HOME, real local
  git repos as the super repo and the per-plugin clone sources,
  fake omarchy verbs):
  `python3 -m unittest discover -s tests`.
