#!/usr/bin/env python3
# Tests for somacomarchy.manager v0.1.3's logic: the fleet probe
# (bin/manager-probe + bin/managerlib), the super-repo fetch
# (against a real local git repo holding fleet.json only), the
# per-plugin repo clones (real local git repos, one per plugin,
# manifest at the root), the install/update path (against fake
# omarchy / omarchy-shell verbs on PATH), and the panel settings
# store (bin/manager-state). VM-side and headless: no real
# Omarchy shell is involved. QML device rendering is not covered
# here and is graded UNVERIFIED in BUILD.md.
#
# The safety property under test (SOM-DOC-11027): row state is
# computed from the CLONED repo's manifest bytes against the
# INSTALLED manifest bytes. fleet.json's version is a claim the
# clone verifies; a disagreement is an unknown row with the
# reason, never a verdict. An installed build ahead of its repo
# (the founder's RYD branch build) is never overwritten.
#
# The v0.1.3 properties: the install verb fetches the fleet
# index itself, so a cold box state installs and updates
# (TestColdState), and no verdict the verb produces may print
# the literal None — a failure names the path or field it
# needed (TestVerdictHygiene).
#
# The v0.1.5 properties (the update-all rehearsal's conviction):
# the install verb runs fetch_repo() before grading, so a
# STALE fetched copy in the state dir never grades an install
# (TestInstallFreshFacts), and the verbs' exit codes agree
# with their verdicts — a failed verdict exits non-zero
# (TestVerbExitCodes).
#
# Run: python3 -m unittest discover -s tests -v

import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
BIN = os.path.join(PLUGIN, "bin")
sys.path.insert(0, BIN)

_loader = importlib.machinery.SourceFileLoader(
    "managerlib", os.path.join(BIN, "managerlib.py"))
_spec = importlib.util.spec_from_loader("managerlib", _loader)
lib = importlib.util.module_from_spec(_spec)
_loader.exec_module(lib)

_loader2 = importlib.machinery.SourceFileLoader(
    "manager_probe", os.path.join(BIN, "manager-probe"))
_spec2 = importlib.util.spec_from_loader("manager_probe", _loader2)
probe = importlib.util.module_from_spec(_spec2)
_loader2.exec_module(probe)

TESSERA_NOTE = ("The repo currently serves v0.11.0; v0.12.0 is "
                "the local tranche and lands in the repo when "
                "the founder pushes it.")
RYD_NOTE = ("The imbued build (v0.5.0: chat, update contract, "
            "patch queue) lives on branch imbuement-first-class. "
            "A default plugin add installs the default branch.")


def write_plugin_root(path, pid, name, version, manifest_id=None):
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, "manifest.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"id": manifest_id or pid, "name": name,
                   "version": version,
                   "kinds": ["service", "panel"], "keepLoaded": True,
                   "schemaVersion": 1,
                   "entryPoints": {"panel": "Panel.qml",
                                   "service": "Service.qml"}}, fh)
    with open(os.path.join(path, "Panel.qml"), "w",
              encoding="utf-8") as fh:
        fh.write("// fake panel for %s\n" % pid)
    return path


def git(*args, cwd=None):
    subprocess.run(["git"] + list(args), cwd=cwd, check=True,
                   capture_output=True, text=True)


def git_repo(path):
    git("init", "-q", cwd=path)
    git("config", "user.email", "test@example.invalid", cwd=path)
    git("config", "user.name", "Test", cwd=path)
    git("add", "-A", cwd=path)
    git("commit", "-qm", "init", cwd=path)


def git_commit(path, message="change"):
    git("add", "-A", cwd=path)
    git("commit", "-qm", message, cwd=path)


class EnvCase(unittest.TestCase):
    """Base: isolated state/config dirs, a super repo (fleet.json
    only) and per-plugin repos as real local git repos, and fake
    omarchy verbs on PATH."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.state_dir = os.path.join(root, "state")
        self.config_dir = os.path.join(root, "config")
        self.plugins_dir = os.path.join(self.config_dir, "omarchy",
                                        "plugins")
        os.makedirs(self.plugins_dir)
        self.super_src = os.path.join(root, "super-repo")
        os.makedirs(self.super_src)
        self.repos_root = os.path.join(root, "repos")
        os.makedirs(self.repos_root)
        self.repo_paths = {}
        self.fakebin = os.path.join(root, "fakebin")
        os.makedirs(self.fakebin)
        self.omarchy_log = os.path.join(root, "omarchy.log")
        self._write_fake_verbs()
        env = {
            "MANAGER_STATE_DIR": self.state_dir,
            "MANAGER_PLUGINS_DIR": self.plugins_dir,
            "XDG_CONFIG_HOME": self.config_dir,
            "MANAGER_REPO_URL": "file://" + self.super_src,
            "FAKE_OMARCHY_LOG": self.omarchy_log,
            "PATH": self.fakebin + os.pathsep + os.environ["PATH"],
        }
        self._env = mock.patch.dict(os.environ, env)
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self.tmp.cleanup()

    def _write_fake_verbs(self, fail_enable=False):
        body = ('#!/bin/bash\n'
                'echo "$(basename "$0") $*" >> "$FAKE_OMARCHY_LOG"\n')
        if fail_enable:
            body += ('if [[ "$*" == *"plugin enable"* ]]; then\n'
                     '  echo "fake enable failure" >&2\n  exit 1\nfi\n')
        body += "exit 0\n"
        for name in ("omarchy", "omarchy-shell"):
            path = os.path.join(self.fakebin, name)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(body)
            os.chmod(path, 0o755)

    # -- fixture builders -------------------------------------

    def build_plugin_repo(self, pid, name, version, manifest_id=None):
        path = os.path.join(self.repos_root,
                            pid.replace(".", "_"))
        write_plugin_root(path, pid, name, version, manifest_id)
        git_repo(path)
        self.repo_paths[pid] = path
        return "file://" + path

    def entry(self, pid, name, version, status, note=None):
        e = {"id": pid, "name": name, "version": version,
             "status": status,
             "repo": "file://" + self.repo_paths[pid],
             "install": "omarchy plugin add file://%s --enable"
                        % self.repo_paths[pid]}
        if note:
            e["note"] = note
        return e

    def build_standard_fleet(self):
        """The fleet in the shipped shape: four repo entries
        (RYD's repo serves its default branch, 0.4.0, while the
        founder's install runs the 0.5.0 branch build) and the
        two repo:null informational entries."""
        self.build_plugin_repo("somacomarchy.tessera", "Tessera",
                               "0.12.0")
        self.build_plugin_repo("somacomarchy.removeyourdata",
                               "Remove Your Data", "0.4.0")
        self.build_plugin_repo("somacomarchy.conversation",
                               "Conversation", "0.1.0")
        self.build_plugin_repo("somacomarchy.forma", "Forma",
                               "0.2.0")
        fleet = [
            self.entry("somacomarchy.tessera", "Tessera", "0.12.0",
                       "device-proven", TESSERA_NOTE),
            self.entry("somacomarchy.removeyourdata",
                       "Remove Your Data", "0.4.0", "device-proven",
                       RYD_NOTE),
            self.entry("somacomarchy.conversation", "Conversation",
                       "0.1.0", "built"),
            self.entry("somacomarchy.forma", "Forma", "0.2.0",
                       "built"),
            {"id": "somacomarchy.imbue-seat", "name": "Imbue Seat",
             "version": "1.0.0", "status": "built", "repo": None,
             "install": None,
             "note": "Package route, no plugin repo."},
            {"id": "somacomarchy.imbue-theme", "name": "Imbue Theme",
             "version": None, "status": "design", "repo": None,
             "install": None,
             "note": "Design only; nothing to install yet."},
        ]
        return fleet

    def build_super_repo(self, fleet):
        self.fleet = fleet
        with open(os.path.join(self.super_src, "fleet.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(fleet, fh)
        git_repo(self.super_src)

    def commit_super(self, fleet):
        self.fleet = fleet
        with open(os.path.join(self.super_src, "fleet.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(fleet, fh)
        git_commit(self.super_src, "fleet change")

    def set_fleet_claim(self, pid, version):
        fleet = json.loads(json.dumps(self.fleet))
        for e in fleet:
            if e["id"] == pid:
                e["version"] = version
        self.commit_super(fleet)

    def bump_plugin_repo(self, pid, version, manifest_id=None):
        path = self.repo_paths[pid]
        man_path = os.path.join(path, "manifest.json")
        man = json.load(open(man_path))
        man["version"] = version
        if manifest_id:
            man["id"] = manifest_id
        json.dump(man, open(man_path, "w"))
        git_commit(path, "%s %s" % (pid, version))

    def fetch(self):
        result = lib.fetch_repo()
        self.assertTrue(result["ok"], result)
        return result

    def install_dir(self, pid, version, manifest_id=None):
        path = os.path.join(self.plugins_dir, pid)
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, "manifest.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"id": manifest_id or pid, "version": version},
                      fh)
        return path

    def rows_by_id(self):
        status = probe.build_status()
        return status, {r["id"]: r for r in status["fleet"]}


class TestSources(EnvCase):

    def test_seed_fallback_labels_itself(self):
        status = probe.build_status()
        self.assertEqual(status["source"], "seed")
        self.assertFalse(status["repoFetched"])
        self.assertEqual(len(status["fleet"]), 8)
        rows = {r["id"]: r for r in status["fleet"]}
        self.assertIn("somacomarchy.conversation", rows)
        self.assertIn("somacomarchy.manager", rows)
        # The shipped shape: repo:null rows are informational.
        self.assertEqual(rows["somacomarchy.imbue-seat"]["state"],
                         "info")
        self.assertIsNone(rows["somacomarchy.imbue-seat"]["action"])
        self.assertEqual(rows["somacomarchy.imbue-theme"]["state"],
                         "info")
        # No retired keys ride the rows.
        for row in status["fleet"]:
            self.assertNotIn("dir", row)
            self.assertNotIn("canonicalRepo", row)
            self.assertNotIn("sourceNote", row)

    def test_manifest_missing_is_honest(self):
        with mock.patch.dict(os.environ,
                             {"MANAGER_SEED": "/nonexistent/seed.json"}):
            status = probe.build_status()
        self.assertEqual(status["source"], "none")
        self.assertEqual(status["fleet"], [])

    def test_fetch_reads_super_index_and_clones(self):
        self.build_super_repo(self.build_standard_fleet())
        result = self.fetch()
        self.assertEqual(result["action"], "clone")
        self.assertEqual(len(result["plugins"]), 4)
        self.assertTrue(all(p["ok"]
                            for p in result["plugins"].values()))
        entries, source, _detail = lib.load_manifest()
        self.assertEqual(source, "super")
        self.assertEqual(len(entries), 6)
        # Each plugin's own repo was cloned beside the index.
        for pid in ("somacomarchy.tessera", "somacomarchy.forma"):
            self.assertTrue(os.path.isfile(os.path.join(
                lib.clone_dir(pid), "manifest.json")))
        # Second fetch is a pull and still ok.
        result2 = lib.fetch_repo()
        self.assertTrue(result2["ok"], result2)
        self.assertEqual(result2["action"], "pull")


class FleetCase(EnvCase):
    """Base for state/install tests: standard fleet fetched."""

    def setUp(self):
        super().setUp()
        self.build_super_repo(self.build_standard_fleet())
        self.fetch()


class TestStates(FleetCase):

    def test_state_matrix(self):
        # current: tessera installed at the repo version
        self.install_dir("somacomarchy.tessera", "0.12.0")
        # older: conversation installed behind its repo
        self.install_dir("somacomarchy.conversation", "0.0.9")
        # ahead: RYD installed (branch build) ahead of its repo's
        # default branch — no update offered, ever
        self.install_dir("somacomarchy.removeyourdata", "0.5.0")
        # not-installed: forma absent
        _status, rows = self.rows_by_id()
        tess = rows["somacomarchy.tessera"]
        self.assertEqual(tess["state"], "current")
        self.assertEqual(tess["repoVersion"], "0.12.0")
        self.assertEqual(tess["fleetStatus"], "device-proven")
        conv = rows["somacomarchy.conversation"]
        self.assertEqual(conv["state"], "older")
        self.assertEqual(conv["action"], "update")
        ryd = rows["somacomarchy.removeyourdata"]
        self.assertEqual(ryd["state"], "newer")
        self.assertIsNone(ryd["action"])
        forma = rows["somacomarchy.forma"]
        self.assertEqual(forma["state"], "not-installed")
        self.assertEqual(forma["action"], "install")
        self.assertEqual(forma["repoVersion"], "0.2.0")
        seat = rows["somacomarchy.imbue-seat"]
        self.assertEqual(seat["state"], "info")
        self.assertIsNone(seat["action"])
        self.assertIn("Package route", seat["note"])

    def test_note_rides_the_row(self):
        _status, rows = self.rows_by_id()
        self.assertIn("imbuement-first-class",
                      rows["somacomarchy.removeyourdata"]["note"])
        self.assertIn("local tranche",
                      rows["somacomarchy.tessera"]["note"])

    def test_fleet_claim_mismatch_is_unknown(self):
        # The index claims 0.3.0; the repo's manifest reads 0.2.0.
        # The claim is not a verdict: the row goes unknown and
        # names both numbers.
        self.set_fleet_claim("somacomarchy.forma", "0.3.0")
        self.fetch()
        _status, rows = self.rows_by_id()
        forma = rows["somacomarchy.forma"]
        self.assertEqual(forma["state"], "unknown")
        self.assertIn("0.3.0", forma["reason"])
        self.assertIn("0.2.0", forma["reason"])
        self.assertIsNone(forma["action"])

    def test_clone_id_mismatch_is_unknown(self):
        self.bump_plugin_repo("somacomarchy.forma", "0.2.0",
                              manifest_id="somacomarchy.impostor")
        self.fetch()
        _status, rows = self.rows_by_id()
        forma = rows["somacomarchy.forma"]
        self.assertEqual(forma["state"], "unknown")
        self.assertIn("impostor", forma["reason"])
        self.assertIsNone(forma["action"])

    def test_unreadable_occupant_is_unknown_with_reason(self):
        os.makedirs(os.path.join(self.plugins_dir,
                                 "somacomarchy.forma"))
        _status, rows = self.rows_by_id()
        forma = rows["somacomarchy.forma"]
        self.assertTrue(forma["installed"])
        self.assertEqual(forma["state"], "unknown")
        self.assertIn("cannot be read", forma["reason"])

    def test_unorderable_installed_version_is_unknown(self):
        self.install_dir("somacomarchy.conversation", "local-build")
        _status, rows = self.rows_by_id()
        conv = rows["somacomarchy.conversation"]
        self.assertEqual(conv["state"], "unknown")
        self.assertTrue(conv["reason"])
        self.assertIsNone(conv["action"])

    def test_installed_without_clone_is_unknown_with_reason(self):
        self.install_dir("somacomarchy.forma", "0.2.0")
        shutil.rmtree(lib.clone_dir("somacomarchy.forma"))
        _status, rows = self.rows_by_id()
        forma = rows["somacomarchy.forma"]
        self.assertEqual(forma["state"], "unknown")
        self.assertIn("Refresh", forma["reason"])
        self.assertIsNone(forma["action"])


class TestInstall(FleetCase):

    def test_install_conversation_end_to_end(self):
        lines, verdict = lib.install_plugin("somacomarchy.conversation")
        self.assertTrue(
            verdict.startswith("verdict: installed Conversation 0.1.0"),
            verdict)
        target = os.path.join(self.plugins_dir,
                              "somacomarchy.conversation")
        man = json.load(open(os.path.join(target, "manifest.json")))
        self.assertEqual(man["id"], "somacomarchy.conversation")
        self.assertEqual(man["version"], "0.1.0")
        # The clone's .git does not ride into the plugins dir.
        self.assertFalse(os.path.exists(os.path.join(target, ".git")))
        # Enable ran, in the verified order: rescan, then enable.
        with open(self.omarchy_log, encoding="utf-8") as fh:
            calls = fh.read()
        rescan = calls.index("shell rescanPlugins")
        enable = calls.index("plugin enable somacomarchy.conversation")
        self.assertLess(rescan, enable)
        # A fresh install takes no backup.
        self.assertFalse(os.path.exists(
            os.path.join(self.state_dir, "backups")))

    def test_install_refuses_id_collision(self):
        self.install_dir("somacomarchy.forma", "9.9.9",
                         manifest_id="someone.else")
        _lines, verdict = lib.install_plugin("somacomarchy.forma")
        self.assertIn("failed at step check", verdict)
        self.assertIn("different plugin", verdict)
        man = json.load(open(os.path.join(
            self.plugins_dir, "somacomarchy.forma", "manifest.json")))
        self.assertEqual(man["id"], "someone.else")

    def test_install_refuses_unreadable_occupant(self):
        os.makedirs(os.path.join(self.plugins_dir,
                                 "somacomarchy.forma"))
        _lines, verdict = lib.install_plugin("somacomarchy.forma")
        self.assertIn("failed at step check", verdict)

    def test_install_refuses_mismatched_clone(self):
        self.bump_plugin_repo("somacomarchy.forma", "0.2.0",
                              manifest_id="somacomarchy.impostor")
        _lines, verdict = lib.install_plugin("somacomarchy.forma")
        self.assertIn("failed at step check", verdict)
        self.assertIn("mismatched", verdict)
        self.assertFalse(os.path.exists(os.path.join(
            self.plugins_dir, "somacomarchy.forma")))

    def test_install_refuses_claim_mismatch(self):
        self.set_fleet_claim("somacomarchy.forma", "0.3.0")
        self.fetch()
        _lines, verdict = lib.install_plugin("somacomarchy.forma")
        self.assertIn("failed at step check", verdict)
        self.assertIn("disagreement", verdict)
        self.assertFalse(os.path.exists(os.path.join(
            self.plugins_dir, "somacomarchy.forma")))

    def test_install_never_overwrites_ahead_install(self):
        # The RYD case at the verb level: the installed branch
        # build (0.5.0) is ahead of the repo's default branch
        # (0.4.0). The install must refuse and touch nothing.
        target = self.install_dir("somacomarchy.removeyourdata",
                                  "0.5.0")
        marker = os.path.join(target, "BRANCH-BUILD.txt")
        with open(marker, "w", encoding="utf-8") as fh:
            fh.write("the imbued branch build\n")
        _lines, verdict = lib.install_plugin(
            "somacomarchy.removeyourdata")
        self.assertIn("failed at step check", verdict)
        self.assertIn("ahead", verdict)
        self.assertIn("0.5.0", verdict)
        self.assertIn("0.4.0", verdict)
        man = json.load(open(os.path.join(target, "manifest.json")))
        self.assertEqual(man["version"], "0.5.0")
        self.assertTrue(os.path.isfile(marker))
        self.assertFalse(os.path.exists(os.path.join(
            self.state_dir, "backups", "somacomarchy.removeyourdata")))

    def test_update_path_and_backup_outside_plugins(self):
        _l, verdict = lib.install_plugin("somacomarchy.conversation")
        self.assertIn("installed", verdict)
        # The repo moves to 0.2.0 and the index claim follows.
        self.bump_plugin_repo("somacomarchy.conversation", "0.2.0")
        self.set_fleet_claim("somacomarchy.conversation", "0.2.0")
        self.fetch()
        _status, rows = self.rows_by_id()
        self.assertEqual(rows["somacomarchy.conversation"]["state"],
                         "older")
        lines, verdict = lib.install_plugin("somacomarchy.conversation")
        self.assertTrue(
            verdict.startswith("verdict: updated Conversation 0.2.0"),
            verdict)
        # The replaced install was snapshotted under the state
        # dir's backups — and nothing backup-shaped is inside the
        # plugins dir (the duplicate-manifest lesson).
        backups = os.path.join(self.state_dir, "backups",
                               "somacomarchy.conversation")
        stamps = os.listdir(backups)
        self.assertEqual(len(stamps), 1)
        old = json.load(open(os.path.join(
            backups, stamps[0], "manifest.json")))
        self.assertEqual(old["version"], "0.1.0")
        self.assertEqual(sorted(os.listdir(self.plugins_dir)),
                         ["somacomarchy.conversation"])
        new = json.load(open(os.path.join(
            self.plugins_dir, "somacomarchy.conversation",
            "manifest.json")))
        self.assertEqual(new["version"], "0.2.0")

    def test_enable_failure_verdict_names_the_step(self):
        self._write_fake_verbs(fail_enable=True)
        _lines, verdict = lib.install_plugin("somacomarchy.forma")
        self.assertIn("failed at step enable", verdict)
        self.assertIn("plugin enable", verdict)

    def test_install_null_repo_refuses(self):
        _lines, verdict = lib.install_plugin("somacomarchy.imbue-seat")
        self.assertIn("failed at step check", verdict)
        self.assertIn("no plugin repo", verdict)


class TestColdState(EnvCase):
    """The install verb from a cold box state: no state-dir
    clone exists yet. v0.1.3 supersedes the v0.1.1 discipline
    pinned by the old test_install_before_fetch_refuses (the
    verb refused there with 'Refresh first'): the verb now
    fetches the index it grades against, itself — the founder's
    box ran the v0.1.0 verb against the post-11027 index and
    got 'the fleet copy at None has no readable manifest.json',
    a dead end no Refresh order could fix."""

    def setUp(self):
        super().setUp()
        self.build_super_repo(self.build_standard_fleet())
        self.cold_state = os.path.join(self.tmp.name, "cold-state")

    def cold_env(self):
        return mock.patch.dict(os.environ,
                               {"MANAGER_STATE_DIR": self.cold_state})

    def test_cold_install_fetches_the_index_and_lands(self):
        with self.cold_env():
            _lines, verdict = lib.install_plugin(
                "somacomarchy.conversation")
        self.assertTrue(
            verdict.startswith("verdict: installed Conversation 0.1.0"),
            verdict)
        # The verb fetched the index itself — no Refresh ran.
        self.assertTrue(os.path.isfile(os.path.join(
            self.cold_state, "repo", "fleet.json")))
        man = json.load(open(os.path.join(
            self.plugins_dir, "somacomarchy.conversation",
            "manifest.json")))
        self.assertEqual(man["version"], "0.1.0")

    def test_cold_update_takes_an_old_install_to_current(self):
        # The founder's shape: an old install (0.0.9 against the
        # repo's 0.1.0), nothing fetched yet — the update role of
        # the same verb (the CLI's verb table maps the manager's
        # update to manager-install).
        self.install_dir("somacomarchy.conversation", "0.0.9")
        with self.cold_env():
            _lines, verdict = lib.install_plugin(
                "somacomarchy.conversation")
        self.assertTrue(
            verdict.startswith("verdict: updated Conversation 0.1.0"),
            verdict)
        backups = os.path.join(self.cold_state, "backups",
                               "somacomarchy.conversation")
        self.assertEqual(len(os.listdir(backups)), 1)
        man = json.load(open(os.path.join(
            self.plugins_dir, "somacomarchy.conversation",
            "manifest.json")))
        self.assertEqual(man["version"], "0.1.0")

    def test_cold_unreachable_index_names_url_and_path(self):
        # The failure fixture: the fleet copy genuinely
        # unavailable. The verdict names the URL it tried and
        # the path it tried to put it at — never a bare None.
        with mock.patch.dict(os.environ, {
                "MANAGER_STATE_DIR": self.cold_state,
                "MANAGER_REPO_URL": "file:///nonexistent-fleet-index"}):
            lines, verdict = lib.install_plugin(
                "somacomarchy.conversation")
        self.assertIn("failed at step check", verdict)
        self.assertIn("file:///nonexistent-fleet-index", verdict)
        self.assertIn(os.path.join(self.cold_state, "repo"), verdict)
        self.assertNotIn("None", verdict)
        for line in lines:
            self.assertNotIn("None", line)
        self.assertFalse(os.path.exists(os.path.join(
            self.plugins_dir, "somacomarchy.conversation")))


class TestVerdictHygiene(FleetCase):
    """No verdict (or progress line) the install verb produces
    may print the literal None: a failure names the path or the
    field it needed. Regression for the founder's box verdict
    'the fleet copy at None has no readable manifest.json'
    (v0.1.0 grading the post-11027 index, whose entries carry
    no `dir` key for its verdict to interpolate)."""

    def assert_clean(self, lines, verdict):
        for text in list(lines) + [verdict]:
            self.assertNotIn("None", text)

    def rewrite_plugin_manifest(self, pid, mutate):
        path = os.path.join(self.repo_paths[pid], "manifest.json")
        man = json.load(open(path))
        mutate(man)
        json.dump(man, open(path, "w"))
        git_commit(self.repo_paths[pid], "manifest rewrite")

    def test_verdicts_never_print_none(self):
        forma = "somacomarchy.forma"
        # Unknown id, and the repo-less informational entry.
        self.assert_clean(*lib.install_plugin("somacomarchy.nope"))
        self.assert_clean(*lib.install_plugin("somacomarchy.imbue-seat"))
        # Clone manifest id mismatch.
        self.bump_plugin_repo(forma, "0.2.0",
                              manifest_id="somacomarchy.impostor")
        self.assert_clean(*lib.install_plugin(forma))
        self.rewrite_plugin_manifest(
            forma, lambda m: m.update(id=forma))
        # Clone manifest with no version field: the verdict names
        # the field and the manifest path.
        self.rewrite_plugin_manifest(
            forma, lambda m: m.pop("version", None))
        lines, verdict = lib.install_plugin(forma)
        self.assert_clean(lines, verdict)
        self.assertIn("no version field", verdict)
        self.assertIn("manifest.json", verdict)
        self.rewrite_plugin_manifest(
            forma, lambda m: m.update(version="0.2.0"))
        # Fleet entry with no version claim.
        original = self.fleet
        fleet = json.loads(json.dumps(original))
        for e in fleet:
            if e["id"] == forma:
                e["version"] = None
        self.commit_super(fleet)
        lines, verdict = lib.install_plugin(forma)
        self.assert_clean(lines, verdict)
        self.assertIn("no version claim", verdict)
        self.commit_super(original)
        # Claim/clone disagreement.
        self.set_fleet_claim(forma, "0.3.0")
        self.assert_clean(*lib.install_plugin(forma))
        self.set_fleet_claim(forma, "0.2.0")
        # Ahead install (the RYD shape).
        self.install_dir("somacomarchy.removeyourdata", "0.5.0")
        self.assert_clean(*lib.install_plugin(
            "somacomarchy.removeyourdata"))
        # Unorderable installed version.
        self.install_dir("somacomarchy.tessera", "abc")
        self.assert_clean(*lib.install_plugin("somacomarchy.tessera"))
        # Occupant manifest with no id field.
        occ = os.path.join(self.plugins_dir, forma)
        os.makedirs(occ, exist_ok=True)
        with open(os.path.join(occ, "manifest.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"version": "0.1.0"}, fh)
        lines, verdict = lib.install_plugin(forma)
        self.assert_clean(lines, verdict)
        self.assertIn("no id field", verdict)
        # Occupant manifest with no version field.
        with open(os.path.join(occ, "manifest.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"id": forma}, fh)
        lines, verdict = lib.install_plugin(forma)
        self.assert_clean(lines, verdict)
        self.assertIn("no version field", verdict)
        shutil.rmtree(occ)
        # Enable failure.
        self._write_fake_verbs(fail_enable=True)
        self.assert_clean(*lib.install_plugin("somacomarchy.tessera"))


class TestInstallFreshFacts(FleetCase):
    """The box shape the update-all rehearsal convicted
    (2026-12-03): the state dir's fetched copy of the index is
    stale — it claims forma 0.1.1 while the repo's manifest
    reads 0.2.0 — but the LIVE index agrees with the repo. The
    old verb graded the stale copy and refused on a
    disagreement that fresh facts did not contain. No Refresh
    runs here: the install verb must fetch first and grade
    the fresh facts."""

    def test_stale_fetched_copy_does_not_grade_the_install(self):
        # Seed the stale copy: fetch while the index carries
        # the stale claim, then correct the index upstream.
        self.set_fleet_claim("somacomarchy.forma", "0.1.1")
        self.fetch()
        entries, source, _detail = lib.load_manifest()
        stale = next(e["version"] for e in entries
                     if e["id"] == "somacomarchy.forma")
        self.assertEqual(stale, "0.1.1")
        self.set_fleet_claim("somacomarchy.forma", "0.2.0")
        _lines, verdict = lib.install_plugin("somacomarchy.forma")
        self.assertTrue(
            verdict.startswith("verdict: installed Forma 0.2.0"),
            verdict)
        man = json.load(open(os.path.join(
            self.plugins_dir, "somacomarchy.forma",
            "manifest.json")))
        self.assertEqual(man["version"], "0.2.0")
        # The copy on disk is fresh afterwards.
        entries, source, _detail = lib.load_manifest()
        fresh = next(e["version"] for e in entries
                     if e["id"] == "somacomarchy.forma")
        self.assertEqual(fresh, "0.2.0")


class TestVerbExitCodes(EnvCase):
    """The verbs as an automated pass runs them: subprocesses.
    The verdict line (or the fetch object's `ok`) is the
    operator's receipt; the exit code is what a pass reads.
    The two must agree — before v0.1.5 manager-install exited
    0 on every handled path, and the update pass reported a
    refused row as updated."""

    def setUp(self):
        super().setUp()
        self.build_super_repo(self.build_standard_fleet())

    def run_bin(self, name, *args, extra_env=None):
        env = dict(os.environ)
        if extra_env:
            env.update(extra_env)
        return subprocess.run([os.path.join(BIN, name)] + list(args),
                              capture_output=True, text=True, env=env)

    def test_install_success_exits_zero(self):
        out = self.run_bin("manager-install",
                           "somacomarchy.conversation")
        self.assertEqual(out.returncode, 0,
                         out.stdout + out.stderr)
        self.assertIn("verdict: installed Conversation 0.1.0",
                      out.stdout)

    def test_install_fetch_failure_refuses_nonzero_installs_nothing(self):
        out = self.run_bin(
            "manager-install", "somacomarchy.conversation",
            extra_env={"MANAGER_REPO_URL":
                       "file:///nonexistent-fleet-index"})
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("verdict: failed at step check", out.stdout)
        self.assertIn("could not fetch the fleet index",
                      out.stdout)
        self.assertIn("file:///nonexistent-fleet-index", out.stdout)
        self.assertFalse(os.path.exists(os.path.join(
            self.plugins_dir, "somacomarchy.conversation")))

    def test_install_fresh_disagreement_refuses_nonzero(self):
        # Fresh facts, genuine disagreement: the live index
        # claims 0.3.0, the repo's manifest reads 0.2.0.
        self.set_fleet_claim("somacomarchy.forma", "0.3.0")
        out = self.run_bin("manager-install", "somacomarchy.forma")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("verdict: failed at step check", out.stdout)
        self.assertIn("disagreement", out.stdout)
        self.assertFalse(os.path.exists(os.path.join(
            self.plugins_dir, "somacomarchy.forma")))

    def test_install_usage_exits_nonzero(self):
        out = self.run_bin("manager-install")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("verdict: failed at step check: usage",
                      out.stdout)

    def test_fetch_exit_grades_ok(self):
        out = self.run_bin("manager-fetch")
        self.assertEqual(out.returncode, 0,
                         out.stdout + out.stderr)
        self.assertTrue(json.loads(out.stdout)["ok"])
        out = self.run_bin(
            "manager-fetch",
            extra_env={"MANAGER_REPO_URL":
                       "file:///nonexistent-fleet-index"})
        self.assertNotEqual(out.returncode, 0)
        self.assertFalse(json.loads(out.stdout)["ok"])


class TestStateStore(EnvCase):

    def run_state(self, *args):
        env = dict(os.environ)
        env["MANAGER_STATE_DIR"] = self.state_dir
        return subprocess.run(
            [os.path.join(BIN, "manager-state")] + list(args),
            capture_output=True, text=True, env=env)

    def test_defaults_roundtrip_and_clamps(self):
        out = self.run_state("get")
        self.assertEqual(out.returncode, 0)
        data = json.loads(out.stdout)
        self.assertEqual(data["expanded"], False)
        self.assertEqual(data["refreshIntervalSec"], 60)
        self.assertEqual(self.run_state("set", "expanded",
                                        "true").returncode, 0)
        self.assertEqual(self.run_state("set", "refreshIntervalSec",
                                        "5").returncode, 0)
        data = json.loads(self.run_state("get").stdout)
        self.assertEqual(data["expanded"], True)
        self.assertEqual(data["refreshIntervalSec"], 15)
        self.assertEqual(self.run_state("set", "bogus",
                                        "1").returncode, 2)


if __name__ == "__main__":
    unittest.main()
