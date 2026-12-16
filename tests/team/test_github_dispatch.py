"""Local workflow fixtures exercise the real SQLite dispatcher without credentials."""
import json
import shutil
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/team"))
sys.path.insert(0, str(ROOT / ".agents/skills/campus-global/scripts"))
import dispatch
from workflow import read, save, state_path


class GitHubDispatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        roster = self.root / "spec/github-team.json"
        roster.parent.mkdir()
        shutil.copyfile(ROOT / "spec/github-team.json", roster)
        self.team = json.loads(roster.read_text(encoding="utf-8"))["members"]
        self.coordinator, self.owner = self.team[:2]

    def workflow(self, owner, layer="frontend", base="a" * 12, actor=None):
        slot, module = owner["slot"], owner["module"]
        run = f"gh-{slot}-{layer}-{base}"
        state = {
            "id": run, "member": {"id": f"gh-{slot}", "modules": [module], "layer": layer},
            "github": {"actor": (actor or owner)["id"], "slot": slot, "branch": "codex/six-workflow"},
            "modules": {module: {"worktree": str(self.root / slot / layer), "targets": [module + "-01"],
                                 "submission": None, "checkpoints": {}, "blocked": {}}},
        }
        save(state_path(self.root, run), state)
        return run

    def test_legacy_binding_cannot_reserve_github_workflow(self):
        run = self.workflow(self.owner)
        save(self.root / ".campus/member.local", {"identity": "gh-" + self.owner["slot"]})
        with self.assertRaises(ValueError):
            dispatch.dispatch(self.root, run, "reserve")
        self.assertFalse((self.root / ".campus/global-sessions.sqlite3").exists())

    def test_legacy_workflow_still_uses_only_its_local_binding(self):
        run = self.workflow(self.owner)
        path = state_path(self.root, run)
        state = read(path)
        del state["github"]
        state["member"]["id"] = "legacy"
        save(path, state)
        with self.assertRaises(ValueError):
            dispatch.dispatch_direct(self.root, run, "reserve", self.coordinator)
        (self.root / "spec/github-team.json").unlink()
        save(self.root / ".campus/member.local", {"identity": "other"})
        with self.assertRaises(ValueError):
            dispatch.dispatch(self.root, run, "reserve")
        save(self.root / ".campus/member.local", {"identity": "legacy"})
        reservation = dispatch.dispatch(self.root, run, "reserve")
        self.assertTrue(reservation["launch"])
        dispatch.dispatch(self.root, run, "attach", reservation["ticket"], "legacy-chat")
        self.assertEqual("legacy-chat", dispatch.dispatch(self.root, run, "status")["dispatch"]["session"])
        dispatch.dispatch(self.root, run, "release", reservation["ticket"])
        self.assertIsNone(dispatch.dispatch(self.root, run, "status")["dispatch"])

    def test_mismatched_identities_and_forged_roles_cannot_dispatch(self):
        run = self.workflow(self.owner)
        other = self.team[-1]
        for identity in (other, {**other, "coordinator": True}, {**self.owner, "id": other["id"]},
                         {**self.owner, "module": other["module"]}, {**self.owner, "slot": other["slot"]}):
            with self.subTest(identity=identity), self.assertRaises(ValueError):
                dispatch.dispatch_direct(self.root, run, "reserve", identity)
        self.assertIsNone(dispatch.dispatch_direct(self.root, run, "status", self.owner)["dispatch"])
        self.assertFalse((self.root / ".campus/global-sessions.sqlite3").exists())
        ticket = dispatch.dispatch_direct(self.root, run, "reserve", self.owner)["ticket"]
        with self.assertRaises(ValueError):
            dispatch.dispatch_direct(self.root, run, "release", other, ticket)
        self.assertEqual(ticket, dispatch.dispatch_direct(self.root, run, "status", self.owner)["dispatch"]["ticket"])

    def test_only_the_actual_actor_can_resume_even_for_coordinator_runs(self):
        for actor, other in ((self.owner, self.coordinator), (self.coordinator, self.owner)):
            run = self.workflow(self.owner, base=actor["slot"] * 12, actor=actor)
            ticket = dispatch.dispatch_direct(self.root, run, "reserve", actor)["ticket"]
            dispatch.dispatch_direct(self.root, run, "attach", actor, ticket, "child")
            for action in ("status", "reserve", "attach", "release"):
                with self.subTest(actor=actor["slot"], action=action), self.assertRaises(ValueError):
                    dispatch.dispatch_direct(self.root, run, action, other, ticket, "child")
            dispatch.dispatch_direct(self.root, run, "release", actor, ticket)

    def test_competing_workflow_cannot_expose_another_actors_ticket(self):
        active = self.workflow(self.owner)
        other = self.workflow(self.owner, base="b" * 12, actor=self.coordinator)
        ticket = dispatch.dispatch_direct(self.root, active, "reserve", self.owner)["ticket"]
        for action in ("status", "reserve"):
            with self.subTest(action=action), self.assertRaises(ValueError):
                dispatch.dispatch_direct(self.root, other, action, self.coordinator)
        dispatch.dispatch_direct(self.root, active, "release", self.owner, ticket)
        self.assertTrue(dispatch.dispatch_direct(self.root, other, "reserve", self.coordinator)["launch"])

    def test_changing_the_actor_in_state_cannot_transfer_a_ticket_or_closed_session(self):
        run = self.workflow(self.owner)
        ticket = dispatch.dispatch_direct(self.root, run, "reserve", self.owner)["ticket"]
        dispatch.dispatch_direct(self.root, run, "attach", self.owner, ticket, "child")
        self.workflow(self.owner, actor=self.coordinator)
        with self.assertRaises(ValueError):
            dispatch.dispatch_direct(self.root, run, "release", self.coordinator, ticket)
        self.workflow(self.owner)
        dispatch.dispatch_direct(self.root, run, "release", self.owner, ticket)
        self.workflow(self.owner, actor=self.coordinator)
        self.assertIsNone(dispatch.dispatch_direct(self.root, run, "status", self.coordinator)["last_closed"])

    def test_non_coordinator_cannot_operate_on_another_slot_even_when_the_actor_matches(self):
        other = self.team[-1]
        run = self.workflow(self.owner, actor=other)
        for identity in (other, {**other, "coordinator": True}):
            with self.subTest(identity=identity), self.assertRaises(ValueError):
                dispatch.dispatch_direct(self.root, run, "reserve", identity)

    def test_coordinator_cannot_dispatch_inconsistent_assignments(self):
        run = self.workflow(self.owner, actor=self.coordinator)
        path = state_path(self.root, run)
        original = read(path)
        for key, patch in (("github", {"actor": self.owner["id"]}), ("github", {"slot": "a"}),
                           ("github", {"branch": "main"}), ("member", {"modules": ["M01"]}),
                           ("member", {"id": "gh-a"}), ("member", {"layer": "all"})):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                save(path, {**original, key: {**original[key], **patch}})
                dispatch.dispatch_direct(self.root, run, "reserve", self.coordinator)
        self.assertFalse((self.root / ".campus/global-sessions.sqlite3").exists())

    def test_simultaneous_scopes_share_one_reservation_but_layers_are_independent(self):
        runs = [self.workflow(self.owner, base=char * 12) for char in "abcdef"]
        barrier = Barrier(6, timeout=10)

        def reserve(run):
            barrier.wait()
            return dispatch.dispatch_direct(self.root, run, "reserve", self.owner)

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(reserve, runs))
        winners = [result for result in results if result["launch"]]
        self.assertEqual(1, len(winners))
        winner = winners[0]
        for result in results:
            if not result["launch"]:
                self.assertEqual({"workflow": winner["workflow"], "ticket": winner["ticket"], "session": None},
                                 result["dispatch"])
                with self.assertRaises(ValueError):
                    dispatch.dispatch_direct(self.root, result["workflow"], "release", self.owner, winner["ticket"])
        backend = self.workflow(self.owner, layer="backend")
        self.assertTrue(dispatch.dispatch_direct(self.root, backend, "reserve", self.owner)["launch"])

    def test_simultaneous_attach_can_only_bind_one_active_workflow_per_session(self):
        reservations = [dispatch.dispatch_direct(self.root, self.workflow(m, actor=self.coordinator),
                                                 "reserve", self.coordinator) for m in self.team]
        barrier = Barrier(6, timeout=10)

        def attach(item):
            barrier.wait()
            try:
                dispatch.dispatch_direct(self.root, item["workflow"], "attach", self.coordinator,
                                         item["ticket"], "same-chat")
                return True
            except ValueError:
                return False

        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(1, sum(pool.map(attach, reservations)))
        sessions = [dispatch.dispatch_direct(self.root, item["workflow"], "status", self.coordinator)
                    ["dispatch"]["session"] for item in reservations]
        self.assertCountEqual(["same-chat", None, None, None, None, None], sessions)

    def test_reconnect_release_and_resume_with_a_new_ticket(self):
        run = self.workflow(self.owner)

        def call(action, *args):
            return dispatch.dispatch_direct(self.root, run, action, self.owner, *args)

        ticket = call("reserve")["ticket"]
        attached = call("attach", ticket, "child")
        self.assertEqual(attached, call("attach", ticket, "child"))
        self.assertEqual("child", call("reserve")["dispatch"]["session"])
        with self.assertRaises(ValueError):
            call("attach", ticket, "different")
        call("release", ticket)
        self.assertIsNone(call("status")["dispatch"])
        self.assertEqual("child", call("status")["last_closed"]["session"])
        replacement = call("reserve")["ticket"]
        self.assertNotEqual(ticket, replacement)
        with self.assertRaises(ValueError):
            call("release", ticket)
        call("attach", replacement, "child")
        self.assertEqual(replacement, call("status")["dispatch"]["ticket"])

    def test_completed_workflow_cannot_launch_again(self):
        run = self.workflow(self.owner)
        path = state_path(self.root, run)
        state = read(path)
        item = state["modules"][self.owner["module"]]
        item["server_completed"] = item["targets"]
        save(path, state)
        reservation = dispatch.dispatch_direct(self.root, run, "reserve", self.owner)
        self.assertFalse(reservation["launch"])
        self.assertIsNone(reservation["dispatch"])
        self.assertEqual("development_complete", reservation["next"]["stage"])

    def test_fanout_runs_all_six_members_concurrently_in_requested_order(self):
        jobs = [{"slot": m["slot"], "run": self.workflow(m, actor=self.coordinator)} for m in reversed(self.team)]
        barrier = Barrier(6, timeout=10)

        def reserve_and_attach(job):
            barrier.wait()
            run = job["run"]
            ticket = dispatch.dispatch_direct(self.root, run, "reserve", self.coordinator)["ticket"]
            return dispatch.dispatch_direct(self.root, run, "attach", self.coordinator, ticket, "chat-" + job["slot"])

        results = dispatch.fanout(jobs, reserve_and_attach)
        self.assertEqual([job["run"] for job in jobs], [r.get("workflow") for r in results], results)
        self.assertEqual(["chat-" + job["slot"] for job in jobs], [r["session"] for r in results])

    def test_fanout_keeps_one_failure_local(self):
        def worker(job):
            if job["slot"] == "d":
                raise RuntimeError("missing requirement")
            return {"done": job["slot"]}

        results = dispatch.fanout(self.team, worker)
        expected = [{"done": m["slot"]} for m in self.team]
        expected[3] = {"slot": "d", "error": "missing requirement"}
        self.assertEqual(expected, results)
        self.assertEqual([], dispatch.fanout([], worker))

    def test_fanout_rejects_invalid_batches_before_any_worker_starts(self):
        for bad in ({"slot": "a"}, {"slot": "g"}, {"slot": "ab"}, {"slot": ""}, {"slot": []}, {}, "a"):
            calls = []
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    dispatch.fanout([{"slot": "a"}, bad], calls.append)
                self.assertEqual([], calls)


if __name__ == "__main__":
    unittest.main()
