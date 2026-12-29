import argparse
import hashlib
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import release_gate as gate


class ReleaseGateTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory(prefix="wise-release-gate-test-")
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        subprocess.run(["git","init","-q"],cwd=self.root,check=True)
        self.write(".gitignore",".tmp/\n")
        self.write("Backend/apps/recommendations/example.py","VALUE = 1\n")
        self.git("add",".")
        self.git("-c","user.name=Fixture","-c","user.email=fixture@example.test","commit","-qm","fixture")

    def git(self,*args):
        subprocess.run(["git",*args],cwd=self.root,check=True,stdout=subprocess.DEVNULL)

    def write(self, name, content):
        p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(content,encoding="utf-8")

    def test_untracked_and_partially_staged_content_invalidates_review(self):
        before=gate.snapshot(self.root)
        self.write("Frontend/lib/example.dart","void main() {}\n")
        one=gate.snapshot(self.root)
        self.assertIn("frontend",one["required_reviews"])
        self.assertNotEqual(before["fingerprint"],one["fingerprint"])
        self.write("Backend/apps/recommendations/example.py","VALUE = 2\n")
        self.git("add","Backend/apps/recommendations/example.py")
        self.write("Backend/apps/recommendations/example.py","VALUE = 1\n")
        two=gate.snapshot(self.root)
        self.assertIn("strategy",two["required_reviews"])
        self.assertNotEqual(one["fingerprint"],two["fingerprint"])
        with self.assertRaisesRegex(ValueError,"Candidate changed"):
            gate.record_review(self.root,one["fingerprint"],"frontend","reviewer","pass","checked")

    def test_ready_is_never_release_approval_and_changes_block(self):
        self.write("Backend/apps/recommendations/example.py","VALUE = 3\n")
        c=gate.snapshot(self.root);fp=c["fingerprint"]
        self.assertEqual(gate.status(self.root,c)["state"],"BLOCKED")
        for domain in c["required_reviews"]:
            gate.record_review(self.root,fp,domain,"independent-reviewer-"+domain,"pass","fixture review")
        self.write(".tmp/benchmark.json","{}")
        gate.record_benchmark(self.root,fp,"pass","fixture benchmark",".tmp/benchmark.json")
        s=gate.read_state(self.root,c)
        # Explicit synthetic regression evidence is only used in this test fixture.
        logs=[]
        for name in ("gate-unit","django","flutter","web-build"):
            file=f".tmp/{name}.log";self.write(file,"fixture passed")
            logs.append({"name":name,"exit_code":0,"log":gate.file_record(self.root,self.root/file)})
        artifacts=[]
        for name in ("index.html","main.dart.js"):
            file=f".tmp/{name}";self.write(file,"fixture build")
            artifacts.append(gate.file_record(self.root,self.root/file))
        s["regression"]={"verdict":"pass","checks":logs,"snapshot_stable":True,"build_artifacts":artifacts}
        gate.save_state(self.root,s)
        status=gate.status(self.root,c)
        self.assertEqual(status["state"],"READY_FOR_HUMAN_REVIEW")
        self.assertEqual(status["release_approval"],"NOT_GRANTED_BY_TOOL")
        duplicate=dict(s["regression"],build_artifacts=[artifacts[0],artifacts[0]])
        self.assertFalse(gate.regression_valid(self.root,duplicate))
        self.write(".tmp/benchmark.json","changed")
        self.assertIn("benchmark:artifact_changed",gate.status(self.root,c)["outstanding"])
        self.write(".tmp/django.log","altered")
        self.assertIn("regression",gate.status(self.root,c)["outstanding"])
        self.write("Backend/apps/recommendations/example.py","VALUE = 4\n")
        newer=gate.snapshot(self.root)
        self.assertEqual(gate.status(self.root,newer)["state"],"BLOCKED")

    def test_failed_rerun_invalidates_previous_regression(self):
        c=gate.snapshot(self.root);fp=c["fingerprint"]
        s=gate.read_state(self.root,c)
        s["regression"]={"verdict":"pass", "snapshot_stable":True}
        gate.save_state(self.root,s)
        # Fixture has no backend virtualenv; launch must fail but old pass must not survive.
        with self.assertRaisesRegex(ValueError,"virtual environment missing"):
            gate.run_checks(self.root,fp,"fixture-flutter")
        self.assertEqual(gate.read_state(self.root,c)["regression"]["verdict"],"fail")
        self.assertIn("regression",gate.status(self.root,c)["outstanding"])

    def prepare_fake_check_tools(self):
        self.write(".gitignore", ".tmp/\n.venv/\n")
        self.write("Backend/.venv/Scripts/python.exe" if os.name == "nt" else "Backend/.venv/bin/python",
                   "fixture launcher, never executed")
        self.write("Frontend/lib/example.dart", "void main() {}\n")
        return gate.snapshot(self.root)

    def simulate_check_subprocesses(self):
        real_run = subprocess.run
        commands = []

        def fake_run(cmd, **kwargs):
            if cmd[0] == "git":
                return real_run(cmd, **kwargs)
            commands.append(cmd)
            kwargs["stdout"].write("fixture passed\n")
            if cmd[:3] == ["fixture-flutter", "build", "web"]:
                output = Path(cmd[cmd.index("--output") + 1])
                output.mkdir(parents=True)
                for name in ("index.html", "main.dart.js"):
                    (output / name).write_text("fixture build", encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0)
        return commands, patch.object(gate.subprocess, "run", side_effect=fake_run)

    def test_serial_checks_keep_full_suite_build_and_record_options(self):
        candidate = self.prepare_fake_check_tools()
        commands, fake_run = self.simulate_check_subprocesses()
        with fake_run, patch.object(gate, "ThreadPoolExecutor", side_effect=AssertionError("parallel launch")):
            self.assertTrue(gate.run_checks(self.root, candidate["fingerprint"], "fixture-flutter",
                                            serial=True, flutter_concurrency=1))
        self.assertEqual(len(commands), 4)
        self.assertEqual(commands[0][1:], ["-m", "unittest", "discover", "-s", "tools", "-p", "test_*.py"])
        self.assertEqual(commands[1][1:], ["check_all.py", "--offline"])
        self.assertEqual(commands[2], ["fixture-flutter", "test", "--no-pub", "--reporter", "expanded",
                                       "--concurrency", "1"])
        self.assertEqual(commands[3][:3], ["fixture-flutter", "build", "web"])
        entry = gate.read_state(self.root, candidate)["regression"]
        self.assertTrue(gate.regression_valid(self.root, entry))
        self.assertEqual(entry["execution"], {"serial": True, "flutter_concurrency": 1})

    def test_default_mode_preserves_parallel_scheduling_and_flutter_defaults(self):
        candidate = self.prepare_fake_check_tools()
        commands, fake_run = self.simulate_check_subprocesses()
        with fake_run, patch.object(gate, "ThreadPoolExecutor", wraps=gate.ThreadPoolExecutor) as executor:
            self.assertTrue(gate.run_checks(self.root, candidate["fingerprint"], "fixture-flutter"))
        executor.assert_called_once_with(max_workers=2)
        self.assertEqual(len(commands), 4)
        self.assertIn(["fixture-flutter", "test", "--no-pub", "--reporter", "expanded"], commands)
        self.assertEqual(commands[-1][:3], ["fixture-flutter", "build", "web"])
        entry = gate.read_state(self.root, candidate)["regression"]
        self.assertEqual(entry["execution"], {"serial": False, "flutter_concurrency": None})
        self.assertTrue(gate.regression_valid(self.root, entry))

    def test_positive_concurrency_validation_and_failed_attempt_evidence(self):
        candidate = gate.snapshot(self.root)
        for value in ("0", "-1", "not-a-number"):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                gate.positive_int(value)
        self.assertEqual(gate.positive_int("1"), 1)
        with self.assertRaisesRegex(ValueError, "positive integer"):
            gate.run_checks(self.root, candidate["fingerprint"], "fixture-flutter", flutter_concurrency=0)
        self.assertIsNone(gate.read_state(self.root, candidate)["regression"])
        with self.assertRaisesRegex(ValueError, "virtual environment missing"):
            gate.run_checks(self.root, candidate["fingerprint"], "fixture-flutter", serial=True, flutter_concurrency=1)
        entry = gate.read_state(self.root, candidate)["regression"]
        self.assertEqual(entry["execution"], {"serial": True, "flutter_concurrency": 1})
        self.assertEqual(entry["verdict"], "fail")
        self.assertFalse(gate.regression_valid(self.root, entry))

    def test_workflow_and_ignore_edits_require_general_review(self):
        self.write("docs/RELEASE_WORKFLOW.md","new workflow")
        self.write("Backend/apps/recommendations/example.py","VALUE = 7\n")
        self.assertIn("general",gate.snapshot(self.root)["required_reviews"])

    def test_test_processes_do_not_inherit_broker_credentials(self):
        backend, front = gate.isolated_environments(self.root / ".tmp", {"PATH":"fixture-path", "LOCALAPPDATA":"real-user-journal", "ZERODHA_API_KEY":"synthetic-key", "RAZORPAY_KEY_SECRET":"synthetic-key"})
        self.assertNotIn("ZERODHA_API_KEY",backend)
        self.assertNotIn("RAZORPAY_KEY_SECRET",front)
        self.assertNotEqual(backend["LOCALAPPDATA"],"real-user-journal")
        self.assertEqual(backend["DJANGO_SETTINGS_MODULE"],"config.settings.test")
        self.assertEqual(backend["FEATURE_AUTOMATED_EXECUTION_ENABLED"],"false")
        self.assertEqual(front["PATH"],"fixture-path")

    def test_strategy_change_requires_replay_evidence(self):
        self.write("Backend/apps/recommendations/example.py","VALUE = 8\n")
        c=gate.snapshot(self.root)
        with self.assertRaisesRegex(ValueError,"Strategy-domain"):
            gate.record_benchmark(self.root,c["fingerprint"],"not-applicable","no evidence",None)

    def test_database_sidecars_and_local_environments_are_rejected(self):
        for path in ("Backend/demo.sqlite3-wal", "Backend/demo.sqlite-shm", "copy.db-journal", "db.sqlite3-journal", "another.DB", "Backup.SQLITE-WAL"):
            with self.subTest(path=path):
                self.assertTrue(gate.private_path(path))
        for path in (".venv/fixture.txt", "Backend/.venv/fixture.txt", ".tmp/capture.png", "Backend/example.sqlite-wal"):
            with self.subTest(path=path):
                self.write(path,"fixture only")
                self.git("add","-f",path)
                with self.assertRaisesRegex(ValueError,"Sensitive path"):
                    gate.snapshot(self.root)
                self.git("reset","-q","HEAD","--",path)
                (self.root/path).unlink()
        self.assertFalse(gate.private_path(".env.example"))
        self.assertFalse(gate.private_path("docs/benchmark.json"))

    def test_failed_review_blocks_and_sensitive_paths_rejected(self):
        c=gate.snapshot(self.root);fp=c["fingerprint"]
        gate.record_review(self.root,fp,"general","reviewer","fail","unresolved finding")
        self.assertIn("review:general",gate.status(self.root,c)["outstanding"])
        self.write("Backend/.env","TEST_FIXTURE=not_a_secret")
        with self.assertRaisesRegex(ValueError,"Sensitive path"):
            gate.snapshot(self.root)


if __name__=="__main__":
    unittest.main()
