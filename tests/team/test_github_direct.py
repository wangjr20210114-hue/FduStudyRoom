"""Offline integration of the shared branch with the normal workflow gates."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/team"))
import github_direct as direct
import workflow as wf
from github_identity import BRANCH, read_team
from policy import PolicyError, git


class DirectTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = root = Path(folder.name).resolve()
        (root / "spec").mkdir()
        for name in ("modules.json", "requirements.json", "github-team.json"):
            shutil.copyfile(ROOT / "spec" / name, root / "spec" / name)
        for skill in wf.SKILLS:
            path = root / "skills" / skill
            path.mkdir(parents=True)
            (path / "SKILL.md").write_text(skill)
        (root / ".gitignore").write_text(".campus/\n")
        self.owner, self.other, *_ = read_team(root)
        git(root, "init", "-b", BRANCH)
        git(root, "add", ".")
        git(root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "-m", "fixture")
        self.base = git(root, "rev-parse", "HEAD").decode().strip()

    def test_plan_skips_accepted_without_opening_orders(self):
        rows = direct.batch(self.root, self.owner, all_members=True)
        self.assertEqual([x["slot"] for x in rows], list("abcdef"))
        self.assertNotIn("IAM-01", rows[0]["requirements"])
        self.assertIn("IAM-02", rows[0]["requirements"])
        self.assertFalse((self.root / ".campus/workflows").exists())
        with self.assertRaisesRegex(PolicyError, "COORDINATOR"):
            direct.batch(self.root, self.other, all_members=True)

    def test_real_checkouts_are_distinct_and_resumable(self):
        rows = direct.batch(self.root, self.owner, all_members=True, start=True)
        self.assertEqual(sum(row.get("launch", False) for row in rows), 6, rows)
        self.assertEqual(len({row["worktree"] for row in rows}), 6)
        for row in rows:
            ctx = wf.read(Path(row["worktree"]) / ".campus/task.local")
            self.assertEqual(ctx["base"], self.base)
            self.assertEqual(ctx["member"]["modules"], [row["module"]])
            self.assertEqual(ctx["module"], "M0" + str(ord(row["slot"]) - 96))
            self.assertFalse(git(row["worktree"], "remote"))
        again = direct.batch(self.root, self.owner, all_members=True, start=True)
        self.assertEqual([row["launch"] for row in again], [False] * 6)
        self.assertEqual([row["dispatch"]["ticket"] for row in again], [row["ticket"] for row in rows])
        self.assertFalse((self.root / ".campus/member.local").exists())

    def test_rejects_wrong_branch_and_unassigned_requirements(self):
        wrong = direct.batch(self.root, self.other, requirements=["IAM-02"], start=True)
        self.assertIn("REQUIREMENT", wrong[0]["error"])
        git(self.root, "switch", "-c", "other")
        with self.assertRaisesRegex(PolicyError, "BRANCH"):
            direct.batch(self.root, self.owner, start=True)

    def test_early_submit_never_calls_publisher(self):
        rows = direct.batch(self.root, self.other, start=True, layer="frontend", requirements=["RES-01"])
        self.assertEqual(len(rows), 1)
        row, = rows
        run = row["workflow"]
        direct.dispatch_direct(self.root, run, "attach", self.other, row["ticket"], "session-b")
        info = direct.batch(self.root, self.owner, all_members=True)[1]
        self.assertEqual(info.get("module"), "M02")
        self.assertEqual(info["owner"], self.other["login"])
        self.assertTrue(info["busy"])
        self.assertNotIn("session-b", str(info))
        self.assertNotIn(row["ticket"], str(info))
        self.assertNotIn(run, str(info))
        self.assertNotIn("error", info)
        with patch("final_delivery.publish") as publish:
            with self.assertRaisesRegex(PolicyError, "NOT_READY"):
                direct.submit(self.root, self.other, run)
            publish.assert_not_called()
        self.assertIsNone(wf.read(wf.state_path(self.root, run))["modules"]["M02"]["submission"])

    def test_export_has_new_files_and_never_stages_original(self):
        f = self.root / "new.ts"
        f.write_text("export const n = 3\n")
        patch_bytes = direct.export_patch(self.root, self.base, ["new.ts"])
        self.assertIn(b"+export const n = 3", patch_bytes)
        self.assertEqual(git(self.root, "diff", "--cached"), b"")
        self.assertTrue(f.exists())

    def test_git_process_inherits_local_proxy_without_copying_tokens(self):
        import github_publish
        with patch.dict("os.environ", {"GH_TOKEN": "not-a-real-token"}, clear=True), \
                patch("urllib.request.getproxies", return_value={"https": "http://127.0.0.1:6789"}):
            env = github_publish.transport_env()
            self.assertEqual(env.get("HTTPS_PROXY"), "http://127.0.0.1:6789")
            self.assertNotIn("GH_TOKEN", env)
        with patch.dict("os.environ", {}, clear=True), \
                patch("urllib.request.getproxies", return_value={"https": "http://user:pw@localhost:6789"}):
            self.assertNotIn("HTTPS_PROXY", github_publish.transport_env())

    def test_staging_checks_evidence_and_does_not_push(self):
        # Exercise the same checkpoint artifacts as the existing workflow suite.
        import test_workflow
        import github_publish
        root = self.root
        fixture = test_workflow.WorkflowTests()
        fixture.q = {"id": "RES-01", "module": "M02", "title": "Room", "layers": ["frontend"],
                     "source": {"kind": "user"}, "acceptance": ["save a room"],
                     "baseline_status": {"frontend": "pending"}}
        wf.save(root / "spec/requirements.json", {"requirements": [fixture.q]})
        git(root, "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
            "commit", "-am", "Update fixture")
        remote = root / ".campus/mock.git"
        git(root, "clone", "--bare", "--no-local", ".", str(remote))
        job, = direct.batch(root, self.other, start=True)
        run, tree = job["workflow"], Path(job["worktree"])
        direct.dispatch_direct(root, run, "attach", self.other, job["ticket"], "local-session-b")
        state = wf.checkpoint(root, run, "M02", "workspace")
        context = wf.read(tree / ".campus/task.local")
        proof = tree / ".campus/tdd.local"
        source = wf.source_snapshot(tree, context)
        data = {"module": {"baseline": fixture.receipt(source)}}
        wf.save(proof, data)
        wf.checkpoint(root, run, "M02", "baseline", proof)
        wf.save(wf.analysis_path(root, state, "M02"), fixture.analysis())
        for stage in ("requirements", "test-plan"):
            wf.checkpoint(root, run, "M02", stage)
        test = tree / "frontend/tests/modules/resource/save.test.ts"
        test.parent.mkdir(parents=True)
        test.write_bytes(b"// fixture test added to the baseline\n")
        source = wf.source_snapshot(tree, context)
        data["requirements"] = {"RES-01": {"version": 2, "completion_mode": "baseline_satisfied",
                                             "baseline": fixture.receipt(source), "green": fixture.receipt(source),
                                             "mutation": fixture.receipt(source, True)}}
        data["module"]["check"] = fixture.receipt(source)
        wf.save(proof, data)
        for stage in ("tdd", "regression"):
            wf.checkpoint(root, run, "M02", stage, proof)
        with patch.object(github_publish, "REMOTE", str(remote)):
            original = test.read_bytes()
            test.write_bytes(b"untested\n")
            with self.assertRaisesRegex(PolicyError, "SOURCE_CHANGED_AFTER_REGRESSION"):
                direct.submit(root, self.other, run)
            test.write_bytes(original)
            receipt = direct.submit(root, self.other, run, kind="test")
            self.assertEqual(receipt["state"], "STAGED")
            self.assertEqual(direct.submit(root, self.other, run), receipt)
            self.assertEqual(git(remote, "rev-parse", BRANCH), git(root, "rev-parse", "HEAD"))
            from final_delivery import queue, push
            self.assertEqual(queue(root)["ready"], ["b"])
            with self.assertRaisesRegex(PolicyError, "INCOMPLETE"):
                push(root, self.other, "b")
        self.assertEqual(git(tree, "diff", "--cached"), b"")
        self.assertFalse(direct.published(root))
        self.assertFalse(direct.batch(root, self.other, start=True)[0]["launch"])
