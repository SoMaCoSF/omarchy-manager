#!/usr/bin/env python3
# Ghost Catalog: SOM-DOC-11023 | somacomarchy.manager | SoMaCoSF
"""Shared logic for the somacomarchy.manager bins.

The fleet's source of truth is the monorepo manifest:
SoMaCoSF/somacomarchy-plugins, file fleet.json at the repo root,
an array of {id, name, dir, version, canonicalRepo, status}.
This module fetches that repo into the plugin's state dir and
reads the manifest from the clone; a bundled seed
(fleet.seed.json, shipped in the plugin) stands in only until a
real manifest has been fetched, and the probe always says which
source a fleet view came from. Nothing here hardcodes the fleet:
rows are built from the manifest at call time.

State vocabulary reuses the fleet UPDATE contract (SOM-DOC-11016):
an installed plugin is current / available (fleet newer) / ahead
(installed newer) / unknown (reason required); the manager adds
the one state the contract's per-plugin checks never see:
not-installed.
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


def load_manifest(root_hint=None):
    """Return (entries, source, detail).

    entries is a list of manifest dicts (possibly empty); source is
    "monorepo" (fetched clone), "seed" (bundled stand-in), or
    "none" (nothing readable — the panel says so, with detail).
    """
    root = root_hint or plugin_root()
    fetched = os.path.join(repo_dir(), "fleet.json")
    data = read_json_file(fetched)
    if isinstance(data, list):
        return data, "monorepo", "fetched from %s" % repo_url()
    data = read_json_file(seed_path(root))
    if isinstance(data, list):
        return data, "seed", ("bundled seed — the monorepo manifest "
                              "has not been fetched yet")
    return [], "none", "no fleet manifest could be read (fetch the " \
                        "monorepo, or restore the bundled seed)"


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


def fleet_rows(entries):
    """One row per manifest entry, with the honest state computed
    from the installed tree — never from the manifest alone."""
    rows = []
    for entry in entries:
        pid = entry.get("id", "")
        row = {
            "id": pid,
            "name": entry.get("name", pid),
            "dir": entry.get("dir", ""),
            "fleetVersion": entry.get("version"),
            "canonicalRepo": entry.get("canonicalRepo"),
            "fleetStatus": entry.get("status"),
            "installed": False,
            "installedVersion": None,
            "enabled": None,
            "state": "unknown",
            "reason": "",
            "sourceNote": "",
            "action": None,  # "install" | "update" | None
        }
        target = os.path.join(plugins_dir(), pid)
        if os.path.isdir(target):
            man = installed_manifest(pid)
            if man is None:
                row["installed"] = True
                row["reason"] = ("a directory occupies the id but its "
                                 "manifest.json cannot be read")
            else:
                row["installed"] = True
                row["installedVersion"] = man.get("version")
                row["enabled"] = shell_enabled(pid)
                cmp = compare_versions(row["installedVersion"],
                                       row["fleetVersion"])
                if cmp is None:
                    row["state"] = "unknown"
                    row["reason"] = ("versions cannot be ordered "
                                     "(installed %r, fleet %r)"
                                     % (row["installedVersion"],
                                        row["fleetVersion"]))
                elif cmp == 0:
                    row["state"] = "current"
                elif cmp < 0:
                    row["state"] = "older"
                    row["action"] = "update"
                else:
                    row["state"] = "newer"
        else:
            row["state"] = "not-installed"
            row["action"] = "install"
        if row["canonicalRepo"]:
            note = ("updates flow from its own repo (%s) — the "
                    "manager reports, it does not switch sources"
                    % row["canonicalRepo"])
            if row["state"] == "older":
                note += ("; fleet copy is %s, installed canonical "
                         "build is %s — update it from its own panel"
                         % (row["fleetVersion"],
                            row["installedVersion"]))
                # The manager never overwrites a canonical install
                # with the fleet copy: that would silently switch
                # the plugin's source.
                row["action"] = None
            row["sourceNote"] = note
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


def fetch_repo():
    """Clone or pull the monorepo into the state dir. Returns a
    result dict; never raises."""
    dest = repo_dir()
    os.makedirs(state_dir(), exist_ok=True)
    if os.path.isdir(os.path.join(dest, ".git")):
        rc, out = run_cmd(["git", "-C", dest, "pull", "--ff-only"])
        action = "pull"
    else:
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        rc, out = run_cmd(["git", "clone", repo_url(), dest])
        action = "clone"
    if rc != 0:
        tail = out.strip().splitlines()[-1] if out.strip() else ""
        return {"ok": False, "action": action,
                "error": "git %s failed (exit %s): %s" % (action, rc, tail)}
    manifest = os.path.join(dest, "fleet.json")
    if not os.path.isfile(manifest):
        return {"ok": False, "action": action,
                "error": ("the monorepo cloned but carries no "
                          "fleet.json at its root yet")}
    head_rc, head_out = run_cmd(["git", "-C", dest, "rev-parse",
                                 "--short", "HEAD"])
    return {"ok": True, "action": action,
            "head": head_out.strip() if head_rc == 0 else None,
            "fetchedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z")}


def install_plugin(pid, runner=None):
    """Install or update one plugin from the fetched monorepo.

    Returns (progress_lines, verdict_line). Steps: check (fleet
    entry + source manifest id match + id-collision refusal),
    snapshot (backup OUTSIDE the plugins dir), copy, enable
    (omarchy-shell shell rescanPlugins, then omarchy plugin
    enable <id> — the by-hand route documented in the Tessera
    panel's README, SOM-DOC-11016-era fleet record).
    """
    runner = runner or run_cmd
    lines = []

    def fail(step, reason):
        return lines, "verdict: failed at step %s: %s" % (step, reason)

    entries, source, _detail = load_manifest()
    entry = next((e for e in entries if e.get("id") == pid), None)
    if entry is None:
        return fail("check", "no fleet entry for %s (manifest source: %s)"
                    % (pid, source))
    src = os.path.join(repo_dir(), entry.get("dir", ""))
    if source != "monorepo" or not os.path.isdir(src):
        return fail("check",
                    "the fleet copy of %s is not on this machine yet — "
                    "Refresh first (manifest source: %s)" % (pid, source))
    src_manifest = read_json_file(os.path.join(src, "manifest.json"))
    if not isinstance(src_manifest, dict):
        return fail("check", "the fleet copy at %s has no readable "
                    "manifest.json" % entry.get("dir"))
    if src_manifest.get("id") != pid:
        return fail("check",
                    "the fleet copy's manifest id is %r, not %r — "
                    "refusing to install a mismatched plugin"
                    % (src_manifest.get("id"), pid))

    target = os.path.join(plugins_dir(), pid)
    replacing = os.path.isdir(target)
    if replacing:
        occupant = installed_manifest(pid)
        if occupant is None:
            return fail("check",
                        "%s exists but its manifest.json cannot be "
                        "read — refusing to replace an unknown occupant"
                        % target)
        if occupant.get("id") != pid:
            return fail("check",
                        "%s is occupied by a different plugin (%s) — "
                        "refusing to replace it"
                        % (target, occupant.get("id")))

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
        shutil.copytree(src, target,
                        ignore=shutil.ignore_patterns(".git"))
    except Exception as exc:
        return fail("copy", "could not copy %s to %s (%s)"
                    % (entry.get("dir"), target, exc))
    lines.append("manager-install: copied %s -> %s"
                 % (entry.get("dir"), target))

    rc, out = runner(["omarchy-shell", "shell", "rescanPlugins"])
    if rc != 0:
        tail = out.strip().splitlines()[-1] if out.strip() else ""
        return fail("enable", "omarchy-shell shell rescanPlugins "
                    "failed (exit %s): %s" % (rc, tail))
    rc, out = runner(["omarchy", "plugin", "enable", pid])
    if rc != 0:
        tail = out.strip().splitlines()[-1] if out.strip() else ""
        return fail("enable", "omarchy plugin enable %s failed "
                    "(exit %s): %s" % (pid, rc, tail))
    lines.append("manager-install: enabled %s (rescanPlugins + "
                 "plugin enable)" % pid)

    version = src_manifest.get("version", entry.get("version", "?"))
    verb = "updated" if replacing else "installed"
    return lines, "verdict: %s %s %s — restart the shell to load it" \
        % (verb, entry.get("name", pid), version)


def main_guard():
    if not __debug__:
        sys.exit(0)
