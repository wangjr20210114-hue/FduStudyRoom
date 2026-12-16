"""Exercise the Huawei release decision without contacting GitHub or the site."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "scripts/final_gate.py"
sys.path.insert(0, str(GATE.parent))
import final_gate


class WorkflowTests(unittest.TestCase):
    def test_intermediate_final_push_cannot_enter_deployment(self):
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        verify, deploy = workflow.split("  deploy-huawei:")
        self.assertIn("needs.verify-package.outputs.final_ready == 'true'", deploy)
        self.assertIn("github.ref != 'refs/heads/codex/final' ||", deploy)
        self.assertIn("needs: verify-package", deploy)
        self.assertIn("github.event_name != 'pull_request'", deploy)
        self.assertIn("vars.HUAWEI_SITE_READY == 'true'", deploy)
        self.assertIn("final_ready: ${{ steps.final_batch.outputs.ready }}", verify)
        self.assertIn("github.ref == 'refs/heads/codex/final' && github.event_name == 'push'", verify)
        self.assertIn("github.event.before", verify)
        self.assertIn("python3 scripts/final_gate.py --verify-pushers", verify)
        self.assertIn("GH_TOKEN: ${{ github.token }}", verify)
        self.assertIn("actions: read", verify)
        self.assertIn("github.ref == 'refs/heads/codex/final' && 7 || 2", verify)


class BatchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "spec").mkdir()
        for name in ("github-team.json", "requirements.json"):
            shutil.copyfile(ROOT / "spec" / name, self.root / "spec" / name)
        self.roster = self.root / "spec/github-team.json"
        self.team = json.loads(self.roster.read_text(encoding="utf-8"))
        self.members = {m["slot"]: m for m in self.team["members"]}
        self.git("init", "-b", "codex/final")
        self.tree = self.git("mktree", data="")
        self.parents = {}
        self.base = self.commit("a", "chore: tool baseline\n\n- Prepare delivery")

    def git(self, *args, data=None, **identity):
        return subprocess.run(
            ["git", *args], cwd=self.root, env={**os.environ, **identity},
            input=data.encode("utf-8") if data is not None else None, capture_output=True, check=True,
        ).stdout.decode("utf-8").strip()

    def commit(self, slot, message, *parents, author="a", committer=None, email=None):
        owner = self.members[committer or slot]
        leader = self.members[author]
        sha = self.git(
            "commit-tree", self.tree, *(arg for p in parents for arg in ("-p", p)),
            data=message, GIT_AUTHOR_NAME=leader["login"],
            GIT_AUTHOR_EMAIL="{id}+{login}@users.noreply.github.com".format(**leader),
            GIT_COMMITTER_NAME=owner["login"],
            GIT_COMMITTER_EMAIL=email or "{id}+{login}@users.noreply.github.com".format(**owner),
        )
        self.parents[sha] = parents[0] if parents else "0" * 40
        return sha

    def message(self, slot):
        ids = dict(a="IAM-02", b="RES-01,RES-02", c="M1-01", d="M2-01", e="M3-01", f="SUP-01")
        layer = "frontend" if slot == "c" else "backend"
        return (f"feat: {slot}\n\n- Deliver changes\n\nRequirements: {ids[slot]}\n"
                f"Campus-Order: gh-{slot}-{layer}-{self.base[:12]}-s0123456789ab\n"
                f"Campus-Evidence: {'f' * 64}\n"
                f"Campus-Batch: {self.base}\nCampus-Slot: {slot}\n")

    def chain(self, slots, start=None):
        head = start or self.base
        for slot in slots:
            head = self.commit(slot, self.message(slot), head)
        return head

    def check_gate(self, expected, head, **event):
        self.git("update-ref", "HEAD", head)
        out = self.root / "output"
        out.write_text("", encoding="utf-8")
        env = dict(os.environ, GITHUB_OUTPUT=str(out), GITHUB_SHA=head,
                   GITHUB_ACTOR=self.members["e"]["login"], GITHUB_ACTOR_ID=str(self.members["e"]["id"]),
                   PREVIOUS_COMMIT=self.parents[head])
        subprocess.run([sys.executable, "-B", GATE], cwd=self.root,
                       env={**env, **event}, check=True, capture_output=True)
        self.assertEqual(out.read_text(encoding="utf-8"), f"ready={str(expected).lower()}\n")

    def test_baseline_and_each_intermediate_skip_until_sixth_then_reset(self):
        head = self.base
        self.check_gate(False, head)
        for slot in "fabcde":
            head = self.chain(slot, head)
            self.check_gate(slot == "e", head)
        self.check_gate(False, self.commit("a", "chore: next round", head))

    def test_rejects_wrong_sequence_unrelated_parent_and_merges(self):
        self.check_gate(False, self.chain("facbde"))
        self.check_gate(False, self.chain("fabbde"))
        other = self.commit("a", "other", self.base)
        self.check_gate(False, self.chain("fabcde", other))
        merge = self.commit("b", self.message("b"), self.chain("fa"), other)
        self.check_gate(False, self.chain("cde", merge))

    def test_rejects_wrong_author_committer_or_account_id_on_earlier_delivery(self):
        first = self.commit("f", self.message("f").replace("\n", "\r\n"), self.base, author="f")
        self.check_gate(True, self.chain("abcde", first))
        for identity in ({"author": "b"}, {"committer": "a"}, {"email": "1+other@users.noreply.github.com"}):
            with self.subTest(identity):
                first = self.commit("f", self.message("f"), self.base, **identity)
                self.check_gate(False, self.chain("abcde", first))

    def test_invalid_or_ambiguous_trailers_do_not_count(self):
        parent = self.chain("fabcd")
        original = self.message("e")
        for old, new in [
            (self.base, "0" * 40), ("Campus-Slot: e\n", ""), ("gh-e-", "gh-c-"),
            (self.base[:12] + "-s", "1" * 12 + "-s"), ("-s0123456789ab", ""),
            ("f" * 64, "f" * 63), ("M3-01", "M3-01,"), ("M3-01", "RES-01"),
            ("Campus-Slot: e", "Campus-Slot: d\nCampus-Slot: e"),
        ]:
            with self.subTest(old=old, new=new):
                self.check_gate(False, self.commit("e", original.replace(old, new), parent))

    def test_last_push_must_match_the_checkout_account_and_single_parent(self):
        head = self.chain("fabcde")
        for field, value in (("GITHUB_ACTOR", "someone"), ("GITHUB_ACTOR_ID", "1"),
                             ("GITHUB_SHA", self.base), ("PREVIOUS_COMMIT", self.base)):
            with self.subTest(field=field):
                self.check_gate(False, head, **{field: value})

    def test_roster_cannot_assign_same_account_twice(self):
        head = self.chain("fabcde")
        self.members["b"].update(login=self.members["a"]["login"], id=self.members["a"]["id"])
        self.roster.write_text(json.dumps(self.team), encoding="utf-8")
        self.check_gate(False, head)

    def test_pushers_must_match_all_five_prior_push_runs(self):
        head = self.chain("fabcde")
        self.git("update-ref", "HEAD", head)
        event = dict(GITHUB_SHA=head, PREVIOUS_COMMIT=self.parents[head],
                     GITHUB_ACTOR=self.members["e"]["login"], GITHUB_ACTOR_ID=str(self.members["e"]["id"]))
        commits = self.git("rev-list", "--reverse", "-6", "HEAD").splitlines()
        runs = [dict(head_sha=sha, head_branch="codex/final", event="push", actor=self.members[slot])
                for sha, slot in zip(commits, "fabcd")]
        with patch.object(final_gate, "run") as api, patch("builtins.print"):
            self.assertFalse(final_gate.ready(self.root, dict(event, GITHUB_SHA=self.base), verify_pushers=True))
            api.assert_not_called()
            api.side_effect = [subprocess.CompletedProcess([], 0, json.dumps({"workflow_runs": [r]})) for r in runs]
            self.assertTrue(final_gate.ready(self.root, event, verify_pushers=True))
            self.assertEqual(api.call_count, 5)
            for call, sha in zip(api.call_args_list, commits):
                self.assertIn("event=push&branch=codex%2Ffinal&head_sha=" + sha, call.args[0][-1])
            api.side_effect = None
            for bad in (dict(head_branch="other"), dict(event="pull_request"), dict(head_sha=self.base),
                        dict(actor=dict(self.members["f"], id=1)), dict(actor=dict(self.members["f"], login="bad"))):
                api.return_value.stdout = json.dumps({"workflow_runs": [dict(runs[0], **bad), *runs[1:]]})
                self.assertFalse(final_gate.ready(self.root, event, verify_pushers=True))
            api.return_value.stdout = '{"workflow_runs":[]}'
            self.assertFalse(final_gate.ready(self.root, event, verify_pushers=True))
            api.side_effect = subprocess.TimeoutExpired("gh", 30)
            with self.assertRaisesRegex(RuntimeError, "retry"):
                final_gate.ready(self.root, event, verify_pushers=True)
