#!/usr/bin/env python3
# Ghost Catalog: SOM-DOC-11027 | somacomarchy.manager | SoMaCoSF
"""Shared logic for the somacomarchy.manager bins.

The fleet's index is the SUPER repo: SoMaCoSF/somacomarchy-plugins
carries fleet.json + README and NO plugin code (SOM-DOC-11025).
fleet.json is an array of {id, name, version, status, repo,
install, note?}: `repo` is the plugin's OWN GitHub repo (one
plugin per repo, manifest at its root — the SOM-DOC-11022
mechanic), `install` the equivalent `omarchy plugin add`
command, `note` a sentence the row shows verbatim. Entries with
repo: null (Imbue Seat, Imbue Theme) are informational rows.

This module fetches the super repo into the plugin's state dir
and reads the index from the clone; a bundled seed
(fleet.seed.json, shipped in the plugin, same shape as the
shipped index) stands in only until a real index has been
fetched, and the probe always says which source a fleet view
came from. Nothing here hardcodes the fleet: rows are built
from the manifest at call time.

Install/update clone the plugin's OWN repo into the state
dir's clones/<id>/; the clone's root IS the plugin. The
clone's manifest id is verified against the fleet id before
anything is placed. The install verb runs fetch_repo()
itself before grading (refresh-first, SOM-DOC-11016): a
cold box state is the normal first-run shape, never a dead
end that waits for a Refresh nobody ran, and a warm state
dir is never graded stale either (v0.1.3 — the check step
used to refuse outright when the index had not been fetched,
and the v0.1.0 verb graded against the retired monorepo
format and printed the missing `dir` key as the literal
None; v0.1.5 — the verb graded the fetched copy the last
Refresh left behind instead of fetching; see BUILD.md).

State from bytes, not claims: a row's state is computed from
the CLONED repo's manifest version against the INSTALLED
manifest version. fleet.json's version is a claim the clone
verifies — when the claim and the clone disagree, the row is
unknown with the reason on it. An installed build ahead of
the clone is never overwritten (the founder's RYD install
runs the imbued branch while the repo's default branch is
older; the manager reads that as ahead and keeps its hands
off). State vocabulary reuses the fleet UPDATE contract
(SOM-DOC-11016): current / older (update available) / newer
(ahead) / unknown (reason required); the manager adds
not-installed and info (repo: null rows).
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time

DEFAULT_REPO_URL = "https://github.com/SoMaCoSF/somacomarchy-plugins"
PLUGIN_ID = "somacomarchy.manager"


def state_dir():
    return os.environ.get(
        "MANAGER_STATE_DIR",
        os.path.join(os.environ.get(
            "XDG_STATE_HOME", os.path.expanduser("~/.local/state")),
            "omarchy", "somacomarchy-manager"))


def plugins_dir():
    return os.environ.get(
        "MANAGER_PLUGINS_DIR",
        os.path.join(os.environ.get(
            "XDG_CONFIG_HOME", os.path.expanduser("~/.config")),
            "omarchy", "plugins"))


def config_dir():
    return os.environ.get(
        "XDG_CONFIG_HOME", os.path.expanduser("~/.config"))


def repo_url():
    return os.environ.get("MANAGER_REPO_URL", DEFAULT_REPO_URL)


def repo_dir():
    return os.path.join(state_dir(), "repo")


def clone_dir(pid):
    return os.path.join(state_dir(), "clones", pid)


def seed_path(plugin_root):
    return os.environ.get(
        "MANAGER_SEED", os.path.join(plugin_root, "fleet.seed.json"))


def plugin_root():
    # bin/ lives one level under the plugin root.
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_json_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _shown(value):
    """Render a possibly-missing field inside a verdict or a
    row reason: a missing value names itself as (missing)
    instead of printing the literal None — a verdict must name
    the path or field it needed, never leak a null."""
    return value if value not in (None, "") else "(missing)"


def load_manifest(root_hint=None):
    """Return (entries, source, detail).

    entries is a list of manifest dicts (possibly empty); source is
    "super" (the fetched super-repo index), "seed" (bundled
    stand-in), or "none" (nothing readable — the panel says so,
    with detail).
    """
    root = root_hint or plugin_root()
    fetched = os.path.join(repo_dir(), "fleet.json")
    data = read_json_file(fetched)
    if isinstance(data, list):
        return data, "super", "fetched from %s" % repo_url()
    data = read_json_file(seed_path(root))
    if isinstance(data, list):
        return data, "seed", ("bundled seed — the fleet index "
                              "has not been fetched yet")
    return [], "none", "no fleet manifest could be read (fetch the " \
                        "fleet index, or restore the bundled seed)"


def compare_versions(a, b):
    """Dotted-numeric compare: -1, 0, 1, or None when either side
    is not a dotted-numeric version (the contract: unorderable is
    unknown, never a guess)."""
    def parts(v):
        if not isinstance(v, str) or not v:
            return None
        out = []
        for piece in v.strip().lstrip("v").split("."):
            m = re.match(r"^(\d+)", piece)
            if not m:
                return None
            out.append(int(m.group(1)))
        return out
    pa, pb = parts(a), parts(b)
    if pa is None or pb is None:
        return None
    n = max(len(pa), len(pb))
    pa += [0] * (n - len(pa))
    pb += [0] * (n - len(pb))
    if pa < pb:
        return -1
    if pa > pb:
        return 1
    return 0


def versions_agree(claim, actual):
    """True when a fleet.json version claim and a manifest's own
    version say the same thing. Orderable versions compare as
    versions; anything else must match as strings."""
    if claim is None or actual is None:
        return claim is actual
    cmp = compare_versions(claim, actual)
    if cmp is not None:
        return cmp == 0
    return str(claim).strip() == str(actual).strip()


def installed_manifest(pid):
    """The installed plugin's manifest dict, or None."""
    path = os.path.join(plugins_dir(), pid, "manifest.json")
    data = read_json_file(path)
    return data if isinstance(data, dict) else None


def shell_enabled(pid):
    """True when the id appears as a key anywhere in shell.json;
    None when shell.json is unreadable or the id is absent (the
    manager does not guess an enabled state it cannot read)."""
    data = read_json_file(os.path.join(config_dir(), "omarchy",
                                       "shell.json"))
    if not isinstance(data, (dict, list)):
        return None

    def walk(node):
        if isinstance(node, dict):
            if pid in node:
                return True
            return any(walk(v) for v in node.values())
        if isinstance(node, list):
            return any(walk(v) for v in node)
        return False

    return True if walk(data) else None


def clone_manifest(pid):
    """The cloned repo's manifest dict for a fleet id, or None
    when the plugin's repo has not been cloned on this machine
    (or its manifest cannot be read)."""
    data = read_json_file(os.path.join(clone_dir(pid),
                                       "manifest.json"))
    return data if isinstance(data, dict) else None


def fleet_rows(entries):
    """One row per index entry. State is computed from bytes:
    the cloned repo's manifest against the installed manifest.
    fleet.json's own version is carried as `fleetVersion` (a
    claim) and never decides a state by itself."""
    rows = []
    for entry in entries:
        pid = entry.get("id", "")
        row = {
            "id": pid,
            "name": entry.get("name", pid),
            "fleetVersion": entry.get("version"),
            "repo": entry.get("repo"),
            "install": entry.get("install"),
            "note": entry.get("note") or "",
            "fleetStatus": entry.get("status"),
            "installed": False,
            "installedVersion": None,
            "repoVersion": None,
            "enabled": None,
            "state": "unknown",
            "reason": "",
            "action": None,  # "install" | "update" | None
        }
        if not entry.get("repo"):
            # Informational row (seat, theme): no repo, no
            # install control; the note is the content.
            row["state"] = "info"
            rows.append(row)
            continue

        target = os.path.join(plugins_dir(), pid)
        installed = os.path.isdir(target)
        man = installed_manifest(pid) if installed else None
        if installed:
            row["installed"] = True
            if man is None:
                row["reason"] = ("a directory occupies the id but "
                                 "its manifest.json cannot be read")
                rows.append(row)
                continue
            row["installedVersion"] = man.get("version")
            row["enabled"] = shell_enabled(pid)

        clone = clone_manifest(pid)
        if clone is None:
            if installed:
                row["reason"] = ("the plugin's repo copy is not on "
                                 "this machine yet — Refresh clones "
                                 "it, then this row is read from bytes")
            else:
                row["state"] = "not-installed"
                row["action"] = "install"
            rows.append(row)
            continue
        row["repoVersion"] = clone.get("version")

        if clone.get("id") != pid:
            row["reason"] = ("the cloned repo's manifest id is %s, "
                             "not the fleet id %s — the fleet record "
                             "and the repo disagree"
                             % (_shown(clone.get("id")), pid))
            rows.append(row)
            continue
        claim = entry.get("version")
        if not versions_agree(claim, row["repoVersion"]):
            row["reason"] = ("fleet.json claims %s but the repo's "
                             "manifest reads %s — the row states "
                             "neither until they agree"
                             % (_shown(claim),
                                _shown(row["repoVersion"])))
            rows.append(row)
            continue

        if not installed:
            row["state"] = "not-installed"
            row["action"] = "install"
            rows.append(row)
            continue
        cmp = compare_versions(row["installedVersion"],
                               row["repoVersion"])
        if cmp is None:
            row["reason"] = ("versions cannot be ordered "
                             "(installed %s, repo %s)"
                             % (_shown(row["installedVersion"]),
                                _shown(row["repoVersion"])))
        elif cmp == 0:
            row["state"] = "current"
        elif cmp < 0:
            row["state"] = "older"
            row["action"] = "update"
        else:
            # Ahead of the repo: a fact, never an update offer,
            # and never overwritten (the RYD branch case).
            row["state"] = "newer"
        rows.append(row)
    return rows


def run_cmd(cmd, timeout=300):
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout)
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except FileNotFoundError:
        return 127, "%s: not found on PATH" % cmd[0]
    except subprocess.TimeoutExpired:
        return 124, "%s: timed out after %ss" % (cmd[0], timeout)


def _tail(out):
    return out.strip().splitlines()[-1] if out.strip() else ""


def clone_or_pull(url, dest, runner=None):
    """Clone url into dest, or pull when dest already clones it.
    A dest whose origin names a different repo is re-cloned —
    the fleet entry's repo is the only source this manager
    trusts for that id. Returns (ok, action, error)."""
    runner = runner or run_cmd
    if os.path.isdir(os.path.join(dest, ".git")):
        rc, out = runner(["git", "-C", dest, "remote", "get-url",
                          "origin"])
        if rc == 0 and out.strip() == url:
            rc, out = runner(["git", "-C", dest, "pull", "--ff-only"])
            if rc == 0:
                return True, "pull", None
            return False, "pull", ("git pull failed (exit %s): %s"
                                   % (rc, _tail(out)))
        shutil.rmtree(dest)
    elif os.path.isdir(dest):
        shutil.rmtree(dest)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    rc, out = runner(["git", "clone", url, dest])
    if rc != 0:
        return False, "clone", ("git clone failed (exit %s): %s"
                                % (rc, _tail(out)))
    return True, "clone", None


def fetch_repo(runner=None):
    """Clone or pull the SUPER repo (the fleet index) into the
    state dir, then refresh every plugin's own repo clone, so
    rows and installs read from local bytes. Returns a result
    dict; never raises. `ok` grades the index fetch itself;
    per-plugin clone outcomes ride in `plugins` with reasons."""
    runner = runner or run_cmd
    dest = repo_dir()
    os.makedirs(state_dir(), exist_ok=True)
    ok, action, err = clone_or_pull(repo_url(), dest, runner)
    if not ok:
        return {"ok": False, "action": action,
                "error": "%s of the fleet index failed: %s"
                         % (action, err)}
    manifest = os.path.join(dest, "fleet.json")
    if not os.path.isfile(manifest):
        return {"ok": False, "action": action,
                "error": ("the fleet index cloned but carries no "
                          "fleet.json at its root yet")}
    head_rc, head_out = runner(["git", "-C", dest, "rev-parse",
                                "--short", "HEAD"])
    entries = read_json_file(manifest)
    plugins = {}
    if isinstance(entries, list):
        for entry in entries:
            url = entry.get("repo")
            pid = entry.get("id", "")
            if not url or not pid:
                continue
            cok, caction, cerr = clone_or_pull(url, clone_dir(pid),
                                               runner)
            plugins[pid] = {"ok": cok, "action": caction,
                            "error": cerr}
    return {"ok": True, "action": action,
            "head": head_out.strip() if head_rc == 0 else None,
            "fetchedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "plugins": plugins}


def install_plugin(pid, runner=None):
    """Install or update one plugin from its OWN repo.

    Returns (progress_lines, verdict_line). Steps: check (the
    fleet index fetched by the verb itself via fetch_repo(),
    fleet entry present, repo named, clone refreshed, clone manifest
    id verified against the fleet id, fleet claim verified
    against the clone, id-collision refusal, ahead refusal),
    snapshot (backup OUTSIDE the plugins dir), copy, enable
    (omarchy-shell shell rescanPlugins, then omarchy plugin
    enable <id> — the sequence `omarchy plugin add` itself
    runs after placing files; verified in the Omarchy source,
    SOM-DOC-11023).
    """
    runner = runner or run_cmd
    lines = []

    def fail(step, reason):
        return lines, "verdict: failed at step %s: %s" % (step, reason)

    # Refresh-first (SOM-DOC-11016's authority rule — the same
    # discipline the CLI's grading runs): the verb runs its own
    # fetch_repo() — the same fetch the Refresh button runs —
    # before it grades anything, so the disagreement check reads
    # the freshly fetched fleet.json, never the copy a previous
    # fetch happened to leave in the state dir. The update-all
    # rehearsal convicted the older shape (2026-12-03): the verb
    # graded the state-dir copy, the copy claimed 0.1.1 against
    # the repo's 0.1.4, and the refusal it printed was a verdict
    # about stale bytes. A fetch failure is a named refusal
    # here, never a silent grade against the stale copy. (The
    # cold-state half of this discipline landed in v0.1.3,
    # BUILD.md.)
    fetched = fetch_repo(runner)
    if not fetched.get("ok"):
        return fail("check", "could not fetch the fleet index "
                    "from %s into %s: %s"
                    % (repo_url(), repo_dir(),
                       fetched.get("error")
                       or "the fetch failed without a reason"))
    lines.append("manager-install: fleet index %s: %s -> %s"
                 % (fetched.get("action"), repo_url(), repo_dir()))
    entries, source, _detail = load_manifest()
    if source != "super":
        return fail("check",
                    "the fleet index at %s could not be read as a "
                    "fleet list after fetching %s — installs grade "
                    "against the fetched index only (manifest "
                    "source: %s)"
                    % (os.path.join(repo_dir(), "fleet.json"),
                       repo_url(), source))
    entry = next((e for e in entries if e.get("id") == pid), None)
    if entry is None:
        return fail("check", "no fleet entry for %s in the fetched "
                    "index at %s"
                    % (pid, os.path.join(repo_dir(), "fleet.json")))
    url = entry.get("repo")
    if not url:
        return fail("check",
                    "%s has no plugin repo — it is an informational "
                    "fleet entry (note: %s)"
                    % (pid, entry.get("note") or "no install route"))

    dest = clone_dir(pid)
    ok, action, err = clone_or_pull(url, dest, runner)
    if not ok:
        return fail("fetch", "could not %s %s: %s" % (action, url, err))
    lines.append("manager-install: %s: %s -> %s" % (action, url, dest))

    src_manifest_path = os.path.join(dest, "manifest.json")
    src_manifest = read_json_file(src_manifest_path)
    if not isinstance(src_manifest, dict):
        return fail("check", "the cloned repo at %s has no readable "
                    "manifest.json (looked at %s)"
                    % (url, src_manifest_path))
    src_id = src_manifest.get("id")
    if not src_id:
        return fail("check",
                    "the cloned repo's manifest at %s carries no "
                    "id field — refusing to install an "
                    "unidentifiable plugin" % src_manifest_path)
    if src_id != pid:
        return fail("check",
                    "the cloned repo's manifest id is %r, not %r — "
                    "refusing to install a mismatched plugin"
                    % (src_id, pid))
    repo_version = src_manifest.get("version")
    if not repo_version:
        return fail("check",
                    "the cloned repo's manifest at %s carries no "
                    "version field — refusing to install an "
                    "unversioned build" % src_manifest_path)
    claim = entry.get("version")
    if not claim:
        return fail("check",
                    "the fleet entry for %s in %s carries no "
                    "version claim — refusing to install on an "
                    "unverifiable claim"
                    % (pid, os.path.join(repo_dir(), "fleet.json")))
    if not versions_agree(claim, repo_version):
        return fail("check",
                    "fleet.json claims %s but the repo's manifest "
                    "reads %s — refusing to install on a disagreement"
                    % (claim, repo_version))

    target = os.path.join(plugins_dir(), pid)
    replacing = os.path.isdir(target)
    if replacing:
        occupant = installed_manifest(pid)
        if occupant is None:
            return fail("check",
                        "%s exists but its manifest.json cannot be "
                        "read — refusing to replace an unknown occupant"
                        % target)
        occupant_id = occupant.get("id")
        if occupant_id != pid:
            if not occupant_id:
                return fail("check",
                            "the installed manifest at %s carries "
                            "no id field — refusing to replace an "
                            "unidentifiable occupant"
                            % os.path.join(target, "manifest.json"))
            return fail("check",
                        "%s is occupied by a different plugin (%s) — "
                        "refusing to replace it"
                        % (target, occupant_id))
        installed_version = occupant.get("version")
        if not installed_version:
            return fail("check",
                        "the installed manifest at %s carries no "
                        "version field — refusing to replace what "
                        "cannot be graded"
                        % os.path.join(target, "manifest.json"))
        if not versions_agree(installed_version, repo_version):
            cmp = compare_versions(installed_version, repo_version)
            if cmp is None:
                return fail("check",
                            "versions cannot be ordered (installed "
                            "%r, repo %r) — refusing to replace what "
                            "cannot be compared"
                            % (installed_version, repo_version))
            if cmp > 0:
                # The RYD rule: an installed build ahead of the
                # repo (a branch build, a local tranche) is never
                # overwritten by the repo copy.
                return fail("check",
                            "installed %s is ahead of the repo's %s "
                            "— refusing to overwrite a newer local "
                            "build" % (installed_version, repo_version))

    # Snapshot OUTSIDE the plugins dir (SOM-DOC-11016: a backup
    # inside ~/.config/omarchy/plugins is a second manifest with
    # the same id and breaks `omarchy plugin add`).
    if replacing:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = os.path.join(state_dir(), "backups", pid, stamp)
        try:
            os.makedirs(os.path.dirname(backup), exist_ok=True)
            shutil.copytree(target, backup)
        except Exception as exc:
            return fail("snapshot", "could not copy the installed "
                        "plugin to %s (%s) — not installing"
                        % (backup, exc))
        lines.append("manager-install: snapshot: pre-install copy at %s"
                     % backup)

    try:
        if replacing:
            shutil.rmtree(target)
        shutil.copytree(dest, target,
                        ignore=shutil.ignore_patterns(".git"))
    except Exception as exc:
        return fail("copy", "could not copy %s to %s (%s)"
                    % (url, target, exc))
    lines.append("manager-install: copied %s (repo clone) -> %s"
                 % (pid, target))

    rc, out = runner(["omarchy-shell", "shell", "rescanPlugins"])
    if rc != 0:
        return fail("enable", "omarchy-shell shell rescanPlugins "
                    "failed (exit %s): %s" % (rc, _tail(out)))
    rc, out = runner(["omarchy", "plugin", "enable", pid])
    if rc != 0:
        return fail("enable", "omarchy plugin enable %s failed "
                    "(exit %s): %s" % (pid, rc, _tail(out)))
    lines.append("manager-install: enabled %s (rescanPlugins + "
                 "plugin enable)" % pid)

    version = repo_version
    verb = "updated" if replacing else "installed"
    return lines, "verdict: %s %s %s — restart the shell to load it" \
        % (verb, entry.get("name", pid), version)


def main_guard():
    if not __debug__:
        sys.exit(0)
