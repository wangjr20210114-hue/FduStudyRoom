"""Offline group exercise. No account switching or remote API calls."""
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/team"))
from github_direct import export_patch
from github_identity import BRANCH, read_team
import final_delivery as final
import github_publish
from policy import PolicyError, git
import workflow as wf


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = root = Path(temp.name).resolve()
        (root / "spec").mkdir()
        shutil.copyfile(ROOT / "spec/github-team.json", root / "spec/github-team.json")
        (root / ".gitignore").write_text(".campus/\n")
        git(root, "init", "-b", BRANCH)
        git(root, "add", ".")
        git(root, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "commit", "-m", "fixture base")
        self.base = git(root, "rev-parse", "HEAD").decode().strip()
        self.remote = root / ".campus/github.git"
        git(root, "clone", "--bare", "--no-local", ".", self.remote)
        self.people = {m["slot"]: m for m in read_team(root)}
        self.patches = {}
        self.states = {}
        for slot, person in self.people.items():
            module = person["module"]
            run = f"gh-{slot}-frontend-{self.base[:12]}-s{'b' * 12}"
            path = slot + ".ts"
            f = root / path
            f.write_text("export const moduleName = '" + module + "'\n")
            self.patches[module] = export_patch(root, self.base, [path])
            f.unlink()
            q = dict(a="IAM-02", b="RES-01", c="M1-01", d="M2-01", e="M3-01", f="SUP-01")[slot]
            msg = (f"test({module}): member delivery\n\n- Add regression case\n\nRequirements: {q}\n"
                   f"Campus-Order: {run}\nCampus-Evidence: {'c' * 64}\nCampus-Batch: {self.base}\nCampus-Slot: {slot}\n")
            state = dict(id=run, base=self.base, history=[],
                         member=dict(id="gh-" + slot, modules=[module], layer="frontend"),
                         github=dict(slot=slot, actor=self.people["a"]["id"], branch=BRANCH),
                         modules={module: dict(submission=None,
                                               checkpoints={"regression": {"evidence_sha256": "c" * 64}})},
                         handoff=dict(id=run, actor=self.people["a"]["login"], paths=[path], requirements=[q],
                                      message=msg, patch_sha256=wf.digest(self.patches[module]),
                                      evidence="offline fixture", evidence_sha256="c" * 64))
            self.states[slot] = wf.state_path(root, run)
            wf.save(self.states[slot], state)
        def validated(root, state, module, proof):
            h = state["handoff"]
            return h["requirements"], proof, h["paths"], self.patches[module]
        for mock in (patch.object(github_publish, "REMOTE", str(self.remote)),
                     patch.object(final.direct, "validated_patch", side_effect=validated)):
            mock.start()
            self.addCleanup(mock.stop)

    def test_correct_account_and_order_required_and_retry_is_idempotent(self):
        self.assertEqual(final.queue(self.root)["next"], "f")
        with self.assertRaisesRegex(PolicyError, "ASSIGNED_GITHUB_ACCOUNT"):
            final.push(self.root, self.people["a"], "f")
        with self.assertRaisesRegex(PolicyError, "WAIT_FOR_F"):
            final.push(self.root, self.people["a"], "a")
        parent = self.base
        for slot in "fabcde":
            user = self.people[slot]
            self.assertEqual(final.queue(self.root)["next"], slot)
            receipt = final.push(self.root, user, slot)
            self.assertEqual(final.push(self.root, user, slot), receipt)
            self.assertEqual(git(self.remote, "rev-parse", BRANCH + "^").decode().strip(), parent)
            parent = receipt["id"]
            actual = git(self.remote, "show", "-s", "--format=%an/%cn", parent).decode().strip()
            self.assertEqual(actual, self.people["a"]["login"] + "/" + user["login"])
        self.assertIsNone(final.queue(self.root)["next"])
        self.assertEqual(git(self.remote, "rev-list", "--count", self.base + ".." + BRANCH).strip(), b"6")
        self.assertEqual(git(self.root, "rev-parse", "HEAD").decode().strip(), self.base)

    def test_before_first_push_all_slots_must_still_match(self):
        self.patches["M05"] = b"unverified edit"
        with self.assertRaisesRegex(PolicyError, "HANDOFF_CHANGED"):
            final.push(self.root, self.people["f"], "f")
        self.assertEqual(git(self.remote, "rev-parse", BRANCH).decode().strip(), self.base)
