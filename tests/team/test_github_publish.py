"""Real Git races against a temporary local bare repository. No network."""
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from subprocess import CompletedProcess
from threading import Barrier, local
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/team"))
import github_publish
from policy import PolicyError, git, git_run

REF = "refs/heads/codex/final"
REMOTE = "https://github.com/wangjr20210114-hue/FduStudyRoom.git"
MESSAGE = "feat(M02): 教室筛选\n\n- 支持按校区筛选\n\nRequirements: RES-01\n"
SIGNER = {"login": "member-2", "id": 102, "slot": "b"}


class PublishTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.root = home / "source"
        self.remote = home / "github.git"
        self.root.mkdir()
        config = home / "global.config"
        config.write_text("[credential]\n\thelper = host-helper\n")
        override = patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1"})
        override.start()
        self.addCleanup(override.stop)
        git(self.root, "init", "--initial-branch=codex/final")
        git(self.root, "config", "user.name", "Local fixture")
        git(self.root, "config", "user.email", "fixture@example.invalid")
        (self.root / "room.txt").write_bytes(b"original\n" * 20)
        git(self.root, "add", ".")
        git(self.root, "commit", "-m", "baseline")
        self.base = git(self.root, "rev-parse", "HEAD").decode().strip()
        git(self.root, "clone", "--bare", "--no-local", ".", str(self.remote))
        self.addCleanup(self.assert_config_unchanged, config)
        redirect = patch.object(github_publish, "git_run", self.local_git)
        redirect.start()
        self.addCleanup(redirect.stop)

    def assert_config_unchanged(self, config):
        self.assertEqual("[credential]\n\thelper = host-helper\n", config.read_text())

    def local_git(self, root, *args, **kwargs):
        if "fetch" in args or "push" in args:
            self.assertIn(REMOTE, args)
            self.assertIn("credential.helper=", args)
            self.assertIn("credential.helper=!gh auth git-credential", args)
            env = kwargs["env"]
            self.assertEqual("0", env["GIT_TERMINAL_PROMPT"])
            self.assertEqual("github.com", env["GH_HOST"])
            self.assertEqual(os.devnull, env["GIT_CONFIG_GLOBAL"])
            self.assertEqual("1", env["GIT_CONFIG_NOSYSTEM"])
            self.assertNotIn("GIT_CONFIG_COUNT", env)
            self.assertNotIn("GIT_ASKPASS", env)
            self.assertFalse(any(key.upper().endswith("_TOKEN") for key in env))
            if "push" in args:
                self.assertRegex(args[-1], "^[0-9a-f]{40}:" + REF + "$")
                self.assertFalse(any(arg.startswith("--force") or arg == "-f" for arg in args))
            else:
                self.assertIn(REF, args)
            args = tuple(str(self.remote) if arg == REMOTE else arg for arg in args)
        return git_run(root, *args, **kwargs)

    def change(self, name, content):
        (self.root / name).write_bytes(content)
        git(self.root, "add", "--", name)
        return git(self.root, "diff", "--binary", "--full-index", "--no-renames",
                   "--cached", self.base, "--", name)

    def publish(self, body, number=1):
        return github_publish.publish(self.root, base=self.base, patch=body, message=MESSAGE,
                                      login=f"member-{number}", user_id=100 + number)

    def sign(self, body, parent, **overrides):
        options = dict(base=self.base, patch=body, message=MESSAGE, login="member-1", user_id=101,
                       committer=SIGNER, expected_tip=parent)
        return github_publish.publish(self.root, **{**options, **overrides})

    def tip(self):
        return git(self.remote, "rev-parse", REF).decode().strip()

    def test_publish_only_supplied_patch_and_preserve_source(self):
        content = bytes(range(256))
        body = self.change("教室.png", content)
        self.change("other.txt", b"unrelated staged file")
        (self.root / "room.txt").write_bytes(b"unstaged")
        before = git(self.root, "status", "--porcelain=v1")
        index = (self.root / ".git/index").read_bytes()
        refs = git(self.root, "show-ref")
        with patch.dict(os.environ, {
            "GH_HOST": "elsewhere.invalid", "GH_TOKEN": "example", "GITHUB_TOKEN": "example",
            "GH_ENTERPRISE_TOKEN": "example", "GITHUB_ENTERPRISE_TOKEN": "example",
            "GIT_AUTHOR_NAME": "another user", "GIT_ASKPASS": "other-helper",
            "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.extraHeader",
            "GIT_CONFIG_VALUE_0": "Authorization: example"
        }):
            commit = self.publish(body)
        self.assertNotEqual(self.base, self.tip(), "The shared branch must advance by the validated patch")
        self.assertEqual(commit, self.tip())
        self.assertEqual(content, git(self.remote, "show", commit + ":教室.png"))
        self.assertEqual(b"original\n" * 20, git(self.remote, "show", commit + ":room.txt"))
        self.assertNotIn(b"other.txt", git(self.remote, "ls-tree", "--name-only", commit))
        identity = "member-1 <101+member-1@users.noreply.github.com>"
        info = git(self.remote, "show", "-s", "--format=format:%an <%ae>%n%cn <%ce>%n%B", commit)
        self.assertEqual(f"{identity}\n{identity}\n{MESSAGE}", info.decode())
        self.assertEqual(index, (self.root / ".git/index").read_bytes())
        self.assertEqual(refs, git(self.root, "show-ref"))
        self.assertEqual(before, git(self.root, "status", "--porcelain=v1"))
        self.assertEqual(b"unstaged", (self.root / "room.txt").read_bytes())
        self.assertFalse((self.root / ".git/FETCH_HEAD").exists())

    def test_six_concurrent_disjoint_submissions_and_late_retry(self):
        changes = [self.change(f"m{i}.txt", str(i).encode()) for i in range(6)]
        first_push = Barrier(6, timeout=60)
        worker = local()

        def race(root, *args, **kwargs):
            if "push" in args and not getattr(worker, "attempted", False):
                worker.attempted = True
                first_push.wait()
            return self.local_git(root, *args, **kwargs)

        with patch.object(github_publish, "git_run", race), ThreadPoolExecutor(max_workers=6) as pool:
            commits = list(pool.map(self.publish, changes, range(6)))
        history = git(self.remote, "rev-list", self.base + ".." + REF).decode().splitlines()
        self.assertCountEqual(commits, history)
        self.assertEqual(6, len(set(commits)))
        for i in range(6):
            self.assertEqual(str(i).encode(), git(self.remote, "show", REF + f":m{i}.txt"))
        first = commits.index(history[-1])
        self.assertEqual(history[-1], self.publish(changes[first], first))
        self.assertEqual(history[0], self.tip(), "Retry must not add a duplicate submission")

    def test_ordered_delivery_requires_both_signer_and_exact_parent(self):
        body = self.change("signed.txt", b"member")
        for parent, signer in ((None, SIGNER), (self.base, None), ("HEAD", SIGNER), (self.base, {})):
            with self.subTest(parent=parent, signer=signer), self.assertRaises(PolicyError):
                self.sign(body, parent, committer=signer)
        self.assertEqual(self.base, self.tip())

    def test_ordered_delivery_preserves_author_and_verifies_exact_receipt_on_retry(self):
        parent = self.publish(self.change("previous.txt", b"prior slot"))
        body = self.change("signed.txt", b"member")
        commit = self.sign(body, parent)
        self.assertEqual(commit, self.tip())
        info = git(self.remote, "show", "-s", "--format=format:%P%n%an <%ae>%n%cn <%ce>%n%B", commit)
        self.assertEqual(f"{parent}\nmember-1 <101+member-1@users.noreply.github.com>\n"
                         f"member-2 <102+member-2@users.noreply.github.com>\n{MESSAGE}", info.decode())
        self.assertEqual(commit, self.sign(body, parent))
        for changed in (dict(expected_tip=self.base), dict(login="another"), dict(user_id=999),
                        dict(committer={**SIGNER, "login": "another"}), dict(committer={**SIGNER, "id": 999}),
                        dict(message=MESSAGE + "extra\n"), dict(patch=self.change("signed.txt", b"other"))):
            with self.subTest(changed=changed), self.assertRaisesRegex(PolicyError, "EXPECTED_TIP_MISMATCH"):
                self.sign(body, parent, **changed)
        self.assertEqual(commit, self.tip())

    def test_plain_commit_never_counts_as_another_members_receipt(self):
        body = self.change("signed.txt", b"member")
        plain = self.publish(body)
        with self.assertRaisesRegex(PolicyError, "EXPECTED_TIP_MISMATCH"):
            self.sign(body, self.base)
        with self.assertRaisesRegex(PolicyError, "CONFLICT_REQUIRES_HUMAN"):
            self.sign(body, plain)
        self.assertEqual(plain, self.tip())

    def test_ordered_delivery_never_retries_on_a_new_parent(self):
        other = self.change("other.txt", b"other")
        body = self.change("signed.txt", b"member")
        attempts = []

        def advance(root, *args, **kwargs):
            if "push" in args:
                attempts.append(args)
                with patch.object(github_publish, "git_run", self.local_git):
                    self.publish(other, 3)
            return self.local_git(root, *args, **kwargs)

        with patch.object(github_publish, "git_run", advance):
            with self.assertRaisesRegex(PolicyError, "EXPECTED_TIP_MISMATCH"):
                self.sign(body, self.base)
        self.assertEqual(1, len(attempts))
        self.assertEqual(b"other", git(self.remote, "show", REF + ":other.txt"))
        self.assertNotIn(b"signed.txt", git(self.remote, "ls-tree", "--name-only", REF))

    def test_ordered_receipt_must_still_be_tip_when_read_back(self):
        other = self.change("other.txt", b"other")
        body = self.change("signed.txt", b"member")

        def advance_after_push(root, *args, **kwargs):
            result = self.local_git(root, *args, **kwargs)
            if "push" in args:
                with patch.object(github_publish, "git_run", self.local_git):
                    self.publish(other, 3)
            return result

        with patch.object(github_publish, "git_run", advance_after_push):
            with self.assertRaisesRegex(PolicyError, "EXPECTED_TIP_MISMATCH"):
                self.sign(body, self.base)
        with self.assertRaisesRegex(PolicyError, "EXPECTED_TIP_MISMATCH"):
            self.sign(body, self.base)
        self.assertEqual(b"2", git(self.remote, "rev-list", "--count", self.base + ".." + REF).strip())

    def test_same_file_different_hunks_require_human(self):
        first = self.change("room.txt", b"first\n" + b"original\n" * 19)
        second = self.change("room.txt", b"original\n" * 19 + b"last\n")
        commit = self.publish(first)
        with self.assertRaisesRegex(PolicyError, "CONFLICT_REQUIRES_HUMAN"):
            self.publish(second, 2)
        with self.assertRaisesRegex(PolicyError, "CONFLICT_REQUIRES_HUMAN"):
            self.publish(first, 2)
        self.assertEqual(commit, self.tip())

    def test_reverted_change_cannot_be_silently_reintroduced(self):
        body = self.change("room.txt", b"withdrawn change\n")
        git(self.root, "commit", "-m", "change")
        git(self.root, "revert", "--no-edit", "HEAD")
        git(self.root, "push", str(self.remote), "HEAD:" + REF)
        reverted = self.tip()
        with self.assertRaisesRegex(PolicyError, "CONFLICT_REQUIRES_HUMAN"):
            self.publish(body)
        self.assertEqual(reverted, self.tip())

    def test_local_commit_not_on_remote_cannot_be_a_base(self):
        before = self.tip()
        git(self.root, "commit", "--allow-empty", "-m", "local only")
        self.base = git(self.root, "rev-parse", "HEAD").decode().strip()
        with self.assertRaisesRegex(PolicyError, "BASE_NOT_ANCESTOR"):
            self.publish(self.change("a.txt", b"member"))
        self.assertEqual(before, self.tip())

    def test_failure_and_false_success_are_not_retried_blindly(self):
        body = self.change("a.txt", b"member")
        for code, expected in ((1, "PUSH_FAILED"), (0, "PUSH_NOT_VERIFIED")):
            attempts = []

            def refused(root, *args, **kwargs):
                if "push" in args:
                    attempts.append(args)
                    return CompletedProcess(args, code, b"", b"untrusted diagnostic")
                return self.local_git(root, *args, **kwargs)

            with self.subTest(code=code), patch.object(github_publish, "git_run", refused):
                with self.assertRaisesRegex(PolicyError, expected) as caught:
                    self.publish(body)
                self.assertNotIn("untrusted diagnostic", str(caught.exception))
                self.assertEqual(1, len(attempts))
                self.assertEqual(self.base, self.tip())

    def test_bounded_retry_can_be_resumed(self):
        other = self.change("other.txt", b"other")
        body = self.change("a.txt", b"member")

        def advance(root, *args, **kwargs):
            if "push" in args:
                with patch.object(github_publish, "git_run", self.local_git):
                    self.publish(other, 2)
            return self.local_git(root, *args, **kwargs)

        with patch.object(github_publish, "MAX_ATTEMPTS", 1), patch.object(github_publish, "git_run", advance):
            with self.assertRaisesRegex(PolicyError, "RETRY_LIMIT"):
                self.publish(body)
        self.assertEqual(b"other", git(self.remote, "show", REF + ":other.txt"))
        self.assertEqual(self.publish(body), self.tip())
        self.assertEqual(b"2", git(self.remote, "rev-list", "--count", self.base + ".." + REF).strip())
