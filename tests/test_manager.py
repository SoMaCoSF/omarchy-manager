#!/usr/bin/env python3
# Tests for somacomarchy.manager's logic: the fleet probe
# (bin/manager-probe + bin/managerlib), the monorepo fetch
# (against a real local git repo), the install/update path
# (against fake omarchy / omarchy-shell verbs on PATH), and the
# panel settings store (bin/manager-state). VM-side and headless:
# no real Omarchy shell is involved. QML device rendering is not
# covered here and is graded UNVERIFIED in BUILD.md.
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


def write_plugin(base, dirname, pid, name, version):
    path = os.path.join(base, dirname)
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, "manifest.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"id": pid, "name": name, "version": version,
                   "kinds": ["service", "panel"], "keepLoaded": True,
                   "schemaVersion": 1,
                   "entryPoints": {"panel": "Panel.qml",
                                   "service": "Service.qml"}}, fh)
    with open(os.path.join(path, "Panel.qml"), "w",
              encoding="utf-8") as fh:
        fh.write("// fake panel for %s\n" % pid)
    return path


FLEET = [
    {"id": "somacomarchy.tessera", "name": "Tessera",
     "dir": "tessera-panel", "version": "0.12.0",
     "canonicalRepo": "https://github.com/SoMaCoSF/omarchy-tessera",
     "status": "DEVICE-PROVEN"},
    {"id": "somacomarchy.conversation", "name": "Conversation",
     "dir": "conversation-panel", "version": "0.1.0",
     "canonicalRepo": None, "status": "BUILT"},
    {"id": "somacomarchy.forma", "name": "Forma",
     "dir": "forma-panel", "version": "0.2.0",
     "canonicalRepo": None, "status": "BUILT"},
]


def git(*args, cwd=None):
    subprocess.run(["git"] + list(args), cwd=cwd, check=True,
                   capture_output=True, text=True)


class EnvCase(unittest.TestCase):
    """Base: isolated state/config dirs, a fake monorepo as a
    real local git repo, and fake omarchy verbs on PATH."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.state_dir = os.path.join(root, "state")
        self.config_dir = os.path.join(root, "config")
        self.plugins_dir = os.path.join(self.config_dir, "omarchy",
                                        "plugins")
        os.makedirs(self.plugins_dir)
        self.repo_src = os.path.join(root, "monorepo")
        os.makedirs(self.repo_src)
        self.fakebin = os.path.join(root, "fakebin")
        os.makedirs(self.fakebin)
        self.omarchy_log = os.path.join(root, "omarchy.log")
        self._write_fake_verbs()
        env = {
            "MANAGER_STATE_DIR": self.state_dir,
            "MANAGER_PLUGINS_DIR": self.plugins_dir,
            "XDG_CONFIG_HOME": self.config_dir,
            "MANAGER_REPO_URL": "file://" + self.repo_src,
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

    def build_monorepo(self, fleet=FLEET, versions=None):
        versions = versions or {}
        for entry in fleet:
            write_plugin(self.repo_src, entry["dir"], entry["id"],
                         entry["name"],
                         versions.get(entry["id"], entry["version"]))
        with open(os.path.join(self.repo_src, "fleet.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(fleet, fh)
        git("init", "-q", cwd=self.repo_src)
        git("config", "user.email", "test@example.invalid",
            cwd=self.repo_src)
        git("config", "user.name", "Test", cwd=self.repo_src)
        git("add", "-A", cwd=self.repo_src)
        git("commit", "-qm", "fleet", cwd=self.repo_src)

    def commit_monorepo(self, message="change"):
        git("add", "-A", cwd=self.repo_src)
        git("commit", "-qm", message, cwd=self.repo_src)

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


class TestStates(EnvCase):

    def setUp(self):
        super().setUp()
        self.build_monorepo()
        self.assertTrue(lib.fetch_repo()["ok"])

    def test_all_five_states(self):
        # current: tessera installed at the fleet version
        self.install_dir("somacomarchy.tessera", "0.12.0")
        # older: conversation installed behind the fleet
        self.install_dir("somacomarchy.conversation", "0.0.9")
        # not-installed: forma absent
        _status, rows = self.rows_by_id()
        self.assertEqual(rows["somacomarchy.tessera"]["state"], "current")
        self.assertEqual(rows["somacomarchy.conversation"]["state"],
                         "older")
        self.assertEqual(rows["somacomarchy.conversation"]["action"],
                         "update")
        self.assertEqual(rows["somacomarchy.forma"]["state"],
                         "not-installed")
        self.assertEqual(rows["somacomarchy.forma"]["action"], "install")

    def test_newer_and_unknown_states(self):
        self.install_dir("somacomarchy.conversation", "0.2.0")
        self.install_dir("somacomarchy.forma", "local-build")
        _status, rows = self.rows_by_id()
        self.assertEqual(rows["somacomarchy.conversation"]["state"],
                         "newer")
        self.assertIsNone(rows["somacomarchy.conversation"]["action"])
        forma = rows["somacomarchy.forma"]
        self.assertEqual(forma["state"], "unknown")
        self.assertTrue(forma["reason"])

    def test_unreadable_occupant_is_unknown_with_reason(self):
        os.makedirs(os.path.join(self.plugins_dir,
                                 "somacomarchy.forma"))
        _status, rows = self.rows_by_id()
        forma = rows["somacomarchy.forma"]
        self.assertTrue(forma["installed"])
        self.assertEqual(forma["state"], "unknown")
        self.assertIn("cannot be read", forma["reason"])

    def test_canonical_older_reports_both_sources_no_action(self):
        self.install_dir("somacomarchy.tessera", "0.11.0")
        _status, rows = self.rows_by_id()
        tess = rows["somacomarchy.tessera"]
        self.assertEqual(tess["state"], "older")
        self.assertIsNone(tess["action"])
        self.assertIn("omarchy-tessera", tess["sourceNote"])
        self.assertIn("0.12.0", tess["sourceNote"])
        self.assertIn("0.11.0", tess["sourceNote"])


class TestManifestSources(EnvCase):

    def test_seed_fallback_labels_itself(self):
        status = probe.build_status()
        self.assertEqual(status["source"], "seed")
        self.assertFalse(status["repoFetched"])
        self.assertEqual(len(status["fleet"]), 7)
        ids = {r["id"] for r in status["fleet"]}
        self.assertIn("somacomarchy.conversation", ids)

    def test_manifest_missing_is_honest(self):
        with mock.patch.dict(os.environ,
                             {"MANAGER_SEED": "/nonexistent/seed.json"}):
            status = probe.build_status()
        self.assertEqual(status["source"], "none")
        self.assertEqual(status["fleet"], [])

    def test_fetch_then_monorepo_source(self):
        self.build_monorepo()
        result = lib.fetch_repo()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["action"], "clone")
        entries, source, _detail = lib.load_manifest()
        self.assertEqual(source, "monorepo")
        self.assertEqual(len(entries), 3)
        # Second fetch is a pull and still ok.
        result2 = lib.fetch_repo()
        self.assertTrue(result2["ok"], result2)
        self.assertEqual(result2["action"], "pull")


class TestInstall(EnvCase):

    def setUp(self):
        super().setUp()
        self.build_monorepo()
        self.assertTrue(lib.fetch_repo()["ok"])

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

    def test_install_refuses_mismatched_source(self):
        bad = os.path.join(self.repo_src, "forma-panel",
                           "manifest.json")
        data = json.load(open(bad))
        data["id"] = "somacomarchy.impostor"
        json.dump(data, open(bad, "w"))
        self.commit_monorepo("break forma id")
        self.assertTrue(lib.fetch_repo()["ok"])
        _lines, verdict = lib.install_plugin("somacomarchy.forma")
        self.assertIn("failed at step check", verdict)
        self.assertIn("mismatched", verdict)

    def test_update_path_and_backup_outside_plugins(self):
        _l, verdict = lib.install_plugin("somacomarchy.conversation")
        self.assertIn("installed", verdict)
        # Fleet moves to 0.2.0.
        write_plugin(self.repo_src, "conversation-panel",
                     "somacomarchy.conversation", "Conversation",
                     "0.2.0")
        fleet = json.load(open(os.path.join(self.repo_src,
                                            "fleet.json")))
        for entry in fleet:
            if entry["id"] == "somacomarchy.conversation":
                entry["version"] = "0.2.0"
        json.dump(fleet, open(os.path.join(self.repo_src,
                                           "fleet.json"), "w"))
        self.commit_monorepo("conversation 0.2.0")
        self.assertTrue(lib.fetch_repo()["ok"])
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

    def test_install_before_fetch_refuses(self):
        # A second, unfetched environment: seed only.
        with mock.patch.dict(os.environ,
                             {"MANAGER_STATE_DIR":
                              os.path.join(self.tmp.name, "fresh-state")}):
            _lines, verdict = lib.install_plugin(
                "somacomarchy.conversation")
        self.assertIn("failed at step check", verdict)
        self.assertIn("Refresh", verdict)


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
