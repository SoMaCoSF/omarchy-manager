<!-- SOM-DOC-11023-v1.0.0 -->
<!-- Ghost Catalog: SOM-DOC-11023 | Somacomarchy manager panel somacomarchy.manager, build record | SoMaCoSF -->

# Somacomarchy panel — build record

Founder directive, 2026-12-02 16:58 PT: "we need the
somacomarchy panel, that manages all the plugins we make" —
said while looking at a fleet home page where some plugins were
download-only and the rest installed from their own repos: the
fleet felt disjointed, and the fix is one manager surface over
one fleet source. Stamp SOM-DOC-11023 pre-assigned by Prime and
recorded in ~/workspace/STAMP-LEDGER.md before dispatch.

The fleet source is the monorepo
`SoMaCoSF/somacomarchy-plugins` (populated in parallel under
SOM-DOC-11022), manifest `fleet.json` at its root, fixed shape:
an array of `{id, name, dir, version, canonicalRepo, status}`.

## The build at a glance

```mermaid
flowchart LR
  M["monorepo<br/>SoMaCoSF/somacomarchy-plugins<br/>fleet.json"] -->|"manager-fetch<br/>clone / pull"| S["state dir<br/>repo/ clone"]
  S --> P["manager-probe<br/>rows + states"]
  SEED["fleet.seed.json<br/>(bundled stand-in)"] -.->|"only until a<br/>manifest is fetched"| P
  PD["~/.config/omarchy/plugins/&lt;id&gt;/<br/>installed manifests"] --> P
  P --> Q["Panel.qml<br/>fleet list + controls"]
  Q -->|"Install / Update tap"| I["manager-install<br/>check → snapshot → copy → enable"]
  S --> I
  I --> PD
  I -->|"backups, never in plugins/"| B["state dir backups/"]
```

## The monorepo was empty at build time

`git clone https://github.com/SoMaCoSF/somacomarchy-plugins`
on 2026-12-02 returned an empty repository — crew A's
population had not landed yet. Per the brief, the manager is
built against the fixed manifest shape with the fetch path
real, and a bundled seed (`fleet.seed.json`, seven entries
seeded from the working trees' own manifests: tessera 0.12.0,
removeyourdata 0.5.0, conversation 0.1.0, imbuuid-mem 0.1.0,
forma 0.2.0, anime 0.1.0, imbue-seat 0.2.0) stands in until a
fetch lands. The probe's JSON names its source
(`monorepo` / `seed` / `none`) and the panel prints it; a live
smoke on this VM showed the honest chain end to end: fetch
clones the empty repo and reports "carries no fleet.json at its
root yet", the probe serves the seed labeled as a seed, and an
install attempt from the seed refuses at check with "Refresh
first". When crew A's push lands, Refresh on a real box picks
the real manifest up with no panel change.

## Enable mechanism — verdict, from the Omarchy source

**Verdict: copy the plugin dir into
`~/.config/omarchy/plugins/<id>/`, then
`omarchy-shell shell rescanPlugins`, then
`omarchy plugin enable <id>`.** A shell restart is not part of
enabling; it is offered separately (the panel's Restart shell
control) to load new QML, the fleet's plugin-update pattern.

Evidence, read in this session from the upstream Omarchy tree
on this VM (~/workspace/somacomarchy-update-work/repo, the
v4.5.0-era checkout from SOM-DOC-11010):

- `bin/omarchy-plugin-add`: clones to a staging dir, validates
  (`omarchy-plugin-validate`), **refuses when the id is already
  used by another manifest**, moves the dir into
  `$PLUGINS_DIR/<id>`, then runs
  `omarchy-shell shell rescanPlugins`, then
  `omarchy-plugin-enable` when `--enable` is set. The manager's
  copy path mirrors this sequence with the monorepo clone as
  the staging source.
- `bin/omarchy-plugin-enable`: calls the shell IPC
  `omarchy-shell shell enablePlugin "<id>" "<placement>"`; on an
  "unknown" answer its own failure text reads "plugin '<id>' is
  not known; run: omarchy-shell shell rescanPlugins" — rescan
  before enable is the prescribed order, not a guess.
- `bin/omarchy-plugin-catalog`: walks
  `~/.config/omarchy/plugins` for `manifest.json` at depth 2 —
  the mechanical proof of the duplicate-manifest lesson: any
  backup folder left inside the plugins dir registers as a
  second plugin with the same id. The manager's snapshots
  therefore live in its state dir, and a test asserts the
  plugins dir holds nothing but the plugin's own dir after an
  update.
- `bin/omarchy-plugin-update`: updates by `git fetch` inside
  the installed checkout — git-managed installs only. A
  manager-copied dir carries no `.git`, so the manager's Update
  is copy-over-with-snapshot, not a delegation to that verb.
- Corroborated by the fleet's own record: the Tessera panel's
  README documents the same by-hand route (drop the folder,
  `omarchy-shell shell rescanPlugins`, `omarchy plugin enable
  <id>`), and `omarchy plugin add --enable` is device-proven on
  the founder's box (Tessera, RYD, 2026-12-02).

## State model

Rows are computed at probe time from two real surfaces — the
manifest entry and the installed dir's `manifest.json` — in the
UPDATE contract's vocabulary (SOM-DOC-11016), reused not
reinvented: contract `available` reads on the row as "update
available" (fleet newer), `ahead` as "ahead of fleet", plus
`not-installed` and `current`. Unorderable versions or an
unreadable occupant manifest are `unknown` with the reason on
the row; a false verdict is treated as worse than none
(contract §1). Enabled state is read from `shell.json` only
when the plugin id appears as a key in it (reported `true`),
otherwise null — never guessed.

Canonical rows: a plugin with `canonicalRepo` set keeps its
source. The manager offers a fresh fleet install when the
plugin is absent, but never overwrites an installed canonical
build with the fleet copy; when the fleet copy is newer, the
row states both versions and names the canonical repo as the
update route. The manager reports; it does not migrate.

## Tests

`tests/test_manager.py`, 15 tests, all green on final bytes
(`python3 -m unittest discover -s tests`): a fake HOME, the
monorepo as a real local git repo cloned over `file://`, and
fake `omarchy` / `omarchy-shell` verbs on PATH that log their
argv. Covered: all five row states; the canonical-older row
(both sources stated, no action); seed fallback labeling;
manifest-missing honesty (`source: none`, empty fleet); fetch
clone-then-pull; **the conversation install end to end** (the
founder's first use: copy lands, manifest reads back, rescan
logged before enable); id-collision refusal (occupant
untouched); unreadable-occupant refusal; mismatched-source
refusal; the update path with the snapshot asserted under the
state dir and the plugins dir asserted clean; enable-failure
verdict naming its step; install-before-fetch refusal; the
settings store round-trip with clamps and unknown-key refusal.

## Honest remainders

- **QML rendering UNVERIFIED** — no QML runtime on this VM.
  Panel/Probe/Service are pattern-built on the device-proven
  conversation panel; delimiter balance verified (Panel.qml
  62/62 braces, 118/118 parens, 10/10 brackets). First device
  render is the acceptance test, as with every fleet panel.
- **The enable sequence is source-verified, not device-run by
  this plugin.** Its two halves are device-proven separately
  (`plugin add --enable` on the founder's box; the by-hand
  route documented in the shipped Tessera README), but no
  manager-driven install has run on a device yet. The
  conversation row's first Install tap on the founder's box is
  that proof.
- **The seed's `dir` values are the working-tree folder
  names.** Crew A's monorepo may choose different dir names;
  the manager reads `dir` from the manifest at runtime, so a
  difference costs nothing — but the seed itself would then be
  stale in that one field and should be re-seeded when the real
  manifest lands.
- The manager does not uninstall, does not place bar widgets
  (enable uses the manifest's declared defaults), and does not
  restart the shell unprompted — the control is there, the tap
  is the operator's.
- Not pushed, not published, no device touched. The dist zip
  is a local package like its siblings'.
