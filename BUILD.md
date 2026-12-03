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

---

## v0.1.1 — the per-plugin rewire (SOM-DOC-11027)

The super repo landed (SOM-DOC-11025) as an index, not a
monorepo: `fleet.json` at `dcb505a` carries
`{id, name, version, status, repo, install, note?}` and no
plugin code, and the four plugins that lacked repos got their
own (SOM-DOC-11024). The v0.1.0 model — copy a `dir` out of
the monorepo clone — had nothing to copy. v0.1.1 rewires the
manager to the shipped shape; stamp SOM-DOC-11027 pre-assigned
by Prime and recorded in ~/workspace/STAMP-LEDGER.md the same
act. The v0.1.0 record above stands as built; this section is
the delta.

```mermaid
flowchart LR
  SR["super repo<br/>somacomarchy-plugins<br/>fleet.json, no code"] -->|"manager-fetch<br/>clone / pull"| S["state dir<br/>repo/ index clone"]
  SR -->|"per entry: repo"| PC["state dir clones/&lt;id&gt;<br/>the plugin's OWN repo<br/>clone root = the plugin"]
  S --> P["manager-probe<br/>rows: clone manifest<br/>vs installed manifest"]
  PC --> P
  PD["~/.config/omarchy/plugins/&lt;id&gt;/"] --> P
  P --> Q["Panel.qml<br/>fleet list + notes + controls"]
  Q -->|"Install / Update tap"| I["manager-install<br/>check → snapshot → copy → enable"]
  PC --> I
  I --> PD
  I -->|"backups, never in plugins/"| B["state dir backups/"]
```

What changed:

- **Fetch** clones/pulls the super repo (index only), then
  clones/pulls every entry's own repo into
  `state/clones/<id>/`. The fetch result's `ok` grades the
  index; per-plugin clone outcomes ride in `plugins` with
  reasons. Probe source vocabulary: `super` replaces
  `monorepo`.
- **Install/update** clone the plugin's own repo (refreshed at
  install time), verify the clone's manifest id equals the
  fleet id and the fleet version claim agrees with the clone,
  then copy the clone root into the plugins dir with the
  v0.1.0 discipline unchanged (snapshot outside the plugins
  dir, id-collision refusal, rescanPlugins → plugin enable).
- **State from bytes, not claims.** A row's state compares
  the cloned repo's manifest version to the installed
  manifest version. fleet.json's version is a claim: when it
  disagrees with the clone, the row is `unknown` and the
  reason names both numbers. The live fleet demonstrates why:
  Tessera's entry claims 0.12.0 while its repo serves 0.11.0
  (the note on the row says exactly that), so the Tessera row
  reads unknown-with-reason until the founder pushes the
  tranche — the panel states neither version as fact.
- **The ahead rule is now structural, not a special case.**
  An installed build ahead of its repo reads `newer` with no
  action offered, and `manager-install` refuses it at check
  ("installed 0.5.0 is ahead of the repo's 0.4.0 — refusing
  to overwrite a newer local build"). This is the founder's
  RYD install: the box runs the imbued branch at 0.5.0 while
  the repo's default branch serves 0.4.0. The v0.1.0
  `canonicalRepo` field, its source notes, and both canonical
  special cases are retired; every entry names its source the
  same way, and an entry's `note` rides on its row verbatim.
- **Repo:null rows** (Imbue Seat, Imbue Theme) render as
  `info`: note shown, no install control, and
  `manager-install` refuses them at check naming the missing
  repo.
- **The seed** was rewritten to the shipped fleet.json shape
  (eight entries, lowercase statuses, `repo`/`install`/`note`
  keys) and stays a labeled offline fallback: the probe names
  it `seed`, the panel prints that, and installs still require
  the fetched index.
- Manifest bumped to **0.1.1**; the description rewritten to
  the per-plugin model.

Tests: `tests/test_manager.py` rewritten to the new harness
(fake HOME; the super repo and each plugin repo as real local
git repos over `file://`; fake omarchy verbs), **21 tests**:
seed shape + labeling (8 entries, info rows, no retired keys
on any row); manifest-missing honesty; fetch clone-then-pull
with all four plugin clones landing; the full state matrix
(current / older→update / not-installed / **newer — the
RYD-shaped row: clone 0.4.0, installed 0.5.0, no action** /
info); notes riding rows verbatim; **fleet-claim-vs-clone
mismatch → unknown naming both versions**; clone id mismatch
→ unknown; unreadable occupant → unknown; unorderable
installed version → unknown; installed-without-clone →
unknown naming Refresh; conversation install end to end from
its own repo (`.git` asserted absent from the placed copy,
rescan logged before enable); id-collision and
unreadable-occupant refusals; mismatched-clone and
claim-mismatch install refusals; **the ahead refusal at the
verb level (installed manifest and a marker file asserted
untouched, no snapshot taken)**; the update path with the
snapshot asserted under the state dir and the plugins dir
asserted clean; enable-failure verdict; install-before-fetch
refusal; null-repo refusal; the settings store round-trip.

Honest remainders, v0.1.1:

- **QML rendering UNVERIFIED** — no QML runtime on this VM.
  Panel.qml changes are the source vocabulary (`super`), the
  state text (repo versions, the ahead line, the info line),
  and the note field replacing `sourceNote`; delimiter
  balance re-verified after the edits (Panel.qml 62/62
  braces, 123/123 parens, 10/10 brackets; Probe.qml 10/10,
  23/23, 2/2). First device render is the acceptance test.
- **The tree is ahead of its repo.** This tree is v0.1.1;
  SoMaCoSF/omarchy-manager (SOM-DOC-11024) serves v0.1.0.
  Pushing the bump is a separate founder-tapped step; nothing
  was pushed in this build, and the fleet index still claims
  manager 0.1.0 — which the clone verifies, so the manager's
  own row reads current against its repo until the bump and
  an index update land together (the super repo's MAINTAINING
  rule).
- Fetch now clones every fleet repo on Refresh: six small
  repos today. A fleet an order of magnitude larger would
  want lazy per-row clones; the install path already clones
  on demand, so the probe's clone-absent unknown is the
  designed degradation if that day comes.
- The v0.1.0 remainders that were not about the fleet source
  stand: no uninstall, no bar-widget placement, no unprompted
  shell restart.

## Container registration — v0.1.2 (2026-12-03, SOM-DOC-11054/11056)

The panel now carries a `chat-surface.json` registration and a
`Content.qml`, so the container can host it. The container
section declares content `Content.qml`, capabilities detach +
duplicate + artifacts, the full SOM-DOC-11058 key map (7
keys), and one artifact: the fetched fleet index itself
(`repo/fleet.json` under this panel's state dir, stateKey
`somacomarchy-manager`). No chat fields: the manager is not
a chat host.

The contained seat renders the fleet's rows from the panel's
own probe — each row's state computed from bytes, with the
view's source (fetched vs seed) named on its face — and
carries the one refresh act, `bin/manager-fetch` (Ctrl+R).
Installs stay per-row taps in the standalone panel: the map
invents no apply-all verb (KB8 honesty) and this seat offers
none. This view is Mission Control's data source (CT34); the
seat is its standing. QML rendering UNVERIFIED until the box.

## v0.1.3 — the None verdict: root cause and fix (2026-12-03)

Founder box evidence: the TUI spawned the manager's own verb
exactly as its verb table maps it (the manager's install AND
update verbs are both `manager-install <plugin-id>`):

```
$ /home/vector/.config/omarchy/plugins/somacomarchy.manager/bin/manager-install somacomarchy.manager
verdict: failed at step check: the fleet copy at None has no readable manifest.json
```

**Root cause, two layers.** The box's installed manager is
v0.1.0. Its `install_plugin` (bin/managerlib.py, pre-11027)
resolved the plugin source inside the super-repo clone:

```python
src = os.path.join(repo_dir(), entry.get("dir", ""))
...
return fail("check", "the fleet copy at %s has no readable "
            "manifest.json" % entry.get("dir"))
```

That shape was correct when the super repo carried plugin
code and fleet entries carried a `dir` key. SOM-DOC-11027
(v0.1.1) retired both: the super repo became an index only,
entries carry per-plugin `repo` URLs and no `dir`. Against
the current index the v0.1.0 path degrades in three steps:
`entry.get("dir", "")` resolves src to the index clone root;
the root IS a directory, so the not-fetched guard passes; the
root carries fleet.json but no manifest.json, so the read
fails — and the verdict interpolates `entry.get("dir")`, the
missing key itself, printing the literal None instead of the
path it looked at. Reproduced byte-for-byte on this VM from
the v0.1.0 bytes (git ca52d6f) against a current-format
fetched index, full-id argument, before any fix.

The shipped-code half: v0.1.2's `install_plugin` already
graded the per-plugin repo correctly, but refused at check
whenever the index had not been fetched into the manager's
own state dir ("the fleet index has not been fetched yet —
Refresh first") — the verb never fetched the index it grades
against, so any cold or stale state clone dead-ended it.

**The fix (this version).**
- Refresh-first: `install_plugin` clone/pulls the fleet index
  (`clone_or_pull(repo_url(), repo_dir())`) before grading —
  the SOM-DOC-11016 authority discipline the CLI's grading
  already runs. A fetch failure refuses at check naming the
  URL, the destination path, and the git error.
- Named-field guards: a clone manifest with no id or no
  version, a fleet entry with no version claim, an occupant
  manifest with no id or no version — each refuses at check
  naming the field and the manifest path, before any
  comparison can render it as a null.
- Row reasons in `fleet_rows` render missing values through
  `_shown()` ("(missing)") instead of `%r` on a null.
- Regression: TestColdState (cold install lands, cold update
  takes a 0.0.9-shape install to current, unreachable index
  names URL + path) and TestVerdictHygiene (a battery of
  failure fixtures asserting no progress line or verdict
  contains the literal None). The v0.1.1-era
  test_install_before_fetch_refuses is superseded — the
  refusal it pinned is the defect — and removed.

**Bootstrap note, stated plainly:** a box still running
v0.1.0 cannot heal through this verb; its index format is
gone. It reaches v0.1.3 through the CLI's generic update
(which clones the manager's own repo), after which
manager-install is self-sufficient from any state. The seed's
manager row is bumped to 0.1.3 with the manifest so the
bundled stand-in stops claiming 0.1.0 for this plugin.

## QML load gate — v0.1.4 (2026-12-03)

- **The gate (fleet law).** Founder order, 2026-12-03
  ~04:28 PT: every panel ships with a load gate, after
  somacomarchy.forma's panel failed to launch on the
  founder's box for a type-mismatched QML initializer no
  structural test could see (forma 0.4.3 proved the
  pattern). `tests/qml_load_gate.py` loads Panel.qml, Service.qml and Content.qml
  under a real Qt6 runtime — the fleet qml-rig's venv,
  stubs and registered types, the surfaces' own processes
  running against a fixture HOME — captures every Qt
  warning, and fails on any invalid-assignment warning
  or any surface that errors or fails to create.
  `tests/test_manager_qml_gate.py` drives it from the suite (stated
  skip when no rig is reachable, the fleet discipline).
- **Result.** First run on the v0.1.3 bytes: PASS —
  all three surfaces created, zero component errors,
  zero invalid assignments, no warnings beyond the rig
  stub's own notices. No defect found; no QML changed.
- **Grades, honestly.** Suite tally in the ship record.
  The gate proves the surfaces INSTANTIATE under a real
  Qt runtime; layout, look and feel on the device remain
  the founder's box grade, as every wave before.

## v0.1.5 — the dishonest verdict: root cause and fix (2026-12-03)

- **The conviction (update-all rehearsal, 2026-12-03).** In a
  sandbox HOME with the fleet installed one version back, the
  rehearsal's `update --all` ran this verb for the manager row
  and it printed `failed at step check: fleet.json claims
  0.1.1 but the repo's manifest reads 0.1.4 — refusing to
  install on a disagreement`, while the pass reported the row
  updated. Two roots, both in this verb:
- **Root 1: the check graded a stale copy.** The disagreement
  check read the state dir's fetched fleet.json — bytes whose
  freshness depended on when a Refresh last ran — instead of
  fetching first. The verb now runs its own `fetch_repo()`
  (the same fetch the Refresh button runs) before
  `load_manifest()` grades anything, so the check reads the
  freshly fetched index. A fetch failure is a named refusal at
  step check, never a silent grade against the stale copy.
  Fixture: TestInstallFreshFacts seeds the state-dir copy
  with the box's exact stale claim (0.1.1 against the repo's
  0.2.0, the live index agreeing with the repo) and the
  install proceeds on fresh facts.
- **Root 2: the exit lied.** The verb exited 0 on every
  handled path by design, failure verdicts included — so a
  pass that read the exit reported a refused row as updated.
  The verdict line stays the operator's receipt; the exit now
  agrees with it: 0 only on installed/updated, 1 on any
  `verdict: failed` (usage included). Fixtures:
  TestVerbExitCodes runs the verb as a subprocess — success
  exits 0; a fetch failure and a genuine disagreement on
  fresh facts each refuse with exit 1 and install nothing.
- **The audit (same two shapes, every verb).**
  `manager-fetch` printed its failure as the JSON `ok` field
  and exited 0: its exit now grades the same `ok` (the JSON
  still carries the reason; the panel reads the field, so its
  surface is unchanged). `manager-restart` printed "restart
  the shell by hand" when the omarchy CLI was missing — no
  restart scheduled — and exited 0: that path now exits 1
  (the MANAGER_NO_RESTART dry run still exits 0; it does
  exactly what it prints). `manager-probe` is unchanged: it
  issues no act and no verdict a pass consumes, and its
  `source` field names the freshness of what it read
  (super/seed/none) on its face. `manager-state` already
  exited 2 on every failure path.
- **Seed.** The bundled seed's manager row moves to 0.1.5
  with the manifest, per the v0.1.3 precedent.
- **Grades, honestly.** Suite 31/31 in tree and from a fresh
  clone of the pushed head (the QML load gate's stated rig
  skip applies in the clone, as before). Device behavior is
  the founder's box grade, as every wave before.
