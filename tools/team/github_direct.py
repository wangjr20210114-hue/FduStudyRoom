"""Coordinate independent orders for the shared GitHub development branch."""
import os
from pathlib import Path
import re
import sys
import tempfile

from commits import message
from github_identity import BRANCH, select_team
from policy import PolicyError, evidence_valid, git, git_run, guard, load, module_for
import workflow as wf

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / ".agents/skills/campus-global/scripts"))
from dispatch import dispatch_direct, fanout


def check_checkout(root):
    if git(root, "branch", "--show-current").decode().strip() != BRANCH:
        raise PolicyError("GITHUB_BRANCH_REQUIRED: " + BRANCH)
    if git(root, "status", "--porcelain"):
        raise PolicyError("GITHUB_COORDINATOR_CHECKOUT_DIRTY: preserve local changes")


def published(root):
    """Only deduplicate direct deliveries. A push is not an acceptance verdict."""
    result = {}
    log = git(root, "log", "--first-parent", "--grep=^Campus-Order: ", "-z", "--format=%H%n%B")
    for entry in log.decode("utf-8").split("\0"):
        sha, _, body = entry.partition("\n")
        order = re.search(r"(?m)^Campus-Order: gh-([a-f])-(frontend|backend)-[0-9a-f]{12}(?:-s[0-9a-f]{12})?$", body)
        proof = re.search(r"(?m)^Campus-Evidence: [0-9a-f]{64}$", body)
        ids = re.search(r"(?m)^Requirements: ([A-Z0-9,-]+)$", body)
        if order and proof and ids:
            for requirement in ids[1].split(","):
                result.setdefault((order[1], order[2], requirement), sha)
    # Another slot can still be working on the previous head. In that case the
    # next fast-forward is deferred and recently verified receipts live locally.
    for path in (root / ".campus/workflows").glob("gh-*/state.local"):
        state = wf.read(path)
        if "github" not in state:
            continue
        for item in state["modules"].values():
            receipt = item["submission"] or {}
            if (receipt.get("provider") == "github" and receipt.get("branch") == BRANCH
                    and receipt.get("state") == "PUBLISHED"):
                for q in receipt["requirements"]:
                    result.setdefault((state["github"]["slot"], state["member"]["layer"], q), receipt["id"])
    return result


def pending_orders(root):
    for path in (root / ".campus/workflows").glob("gh-*/state.local"):
        state = wf.read(path)
        if state.get("github") and any(not item["submission"] for item in state["modules"].values()):
            yield state


def _context(root, state, module):
    return {"member": {**state["member"], "baseline": state["base"]},
            "module": module, "base": state["base"], "policy_root": str(root),
            "delivery": "github", "workflow": state["id"]}


def _checkout(root, state, module):
    # Each slot gets an independent index and refs. No host credentials or writable remotes.
    path = Path(state["modules"][module]["worktree"])
    if path.resolve() != root / ".campus/direct" / state["id"]:
        raise PolicyError("GITHUB_WORKSPACE_MISMATCH")
    ctx = _context(root, state, module)
    task = path / ".campus/task.local"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        git(root, "clone", "--shared", "--no-checkout", "--single-branch", "--no-tags",
            "--branch", BRANCH, str(root), str(path))
        git(path, "checkout", "--detach", state["base"])
        git(path, "remote", "remove", "origin")
        wf.save(task, ctx)
    if (not task.is_file() or wf.read(task) != ctx
            or git(path, "rev-parse", "HEAD").decode().strip() != state["base"]):
        raise PolicyError("WORKTREE_CONTEXT_MISMATCH")
    return path


def _prepare(root, actor, state, module):
    run = state["id"]
    reservation = dispatch_direct(root, run, "reserve", actor)
    if reservation["launch"]:
        try:
            _checkout(root, state, module)
        except Exception:
            # No Single could have started before a launch ticket was returned.
            dispatch_direct(root, run, "release", actor, reservation["ticket"])
            raise
    return reservation


def batch(root, actor, *, all_members=False, layer=None, requirements=None, start=False):
    root = Path(root).resolve()
    members = select_team(root, actor, all_members)
    if all_members and requirements is not None:
        raise PolicyError("GITHUB_PICK_REQUIREMENTS_IN_PERSONAL_MODE")
    if start:
        check_checkout(root)
    base = git(root, "rev-parse", "HEAD").decode().strip()
    policy = load(root)
    catalogue = wf.read(root / "spec/requirements.json")["requirements"]
    delivered = published(root)
    pending = list(pending_orders(root))

    def one(owner):
        slot, module = owner["slot"], owner["module"]
        existing = [s for s in pending if s["github"]["slot"] == slot
                    and (not layer or s["member"]["layer"] == layer)]
        if len(existing) > 1:
            raise PolicyError("GITHUB_SELECT_LAYER_TO_RESUME")
        active = existing[0] if existing else None
        frozen = [s for s in pending if s["github"]["slot"] == slot and s.get("handoff")]
        if frozen and active is None and start:
            raise PolicyError("SLOT_ALREADY_STAGED_IN_THIS_BATCH")
        if active and active["github"]["actor"] != actor["id"]:
            if not start and actor["coordinator"]:
                return {"slot": slot, "module": module, "owner": owner["login"], "launch": False,
                        "title": module_for(policy, module)["title"], "layer": active["member"]["layer"],
                        "busy": True}
            raise PolicyError("GITHUB_ORDER_BELONGS_TO_ANOTHER_ACTOR")
        rows = [q for q in catalogue if q["module"] == module and q.get("execution_owner", "member") == "member"]

        def eligible(side):
            return [q for q in rows if side in q["layers"] and q["baseline_status"][side] in wf.RUNNABLE
                    and (slot, side, q["id"]) not in delivered]

        side = layer or (active["member"]["layer"] if active else
                         ("backend" if eligible("backend") else "frontend"))
        choices = {q["id"]: q for q in eligible(side)}
        ids = requirements if requirements is not None else list(choices)
        if active:
            original = active["modules"][module]["targets"]
            if requirements is not None and sorted(requirements) != sorted(original):
                raise PolicyError("GITHUB_RESUME_ORIGINAL_REQUIREMENTS: " + active["id"])
            ids = original
        elif requirements is not None and (not ids or len(set(ids)) != len(ids) or not set(ids) <= set(choices)):
            raise PolicyError("GITHUB_REQUIREMENT_NOT_RUNNABLE_OR_NOT_ASSIGNED")
        job = {"slot": slot, "owner": owner["login"], "actor": actor["login"], "module": module,
               "title": module_for(policy, module)["title"], "layer": side, "base": active["base"] if active else base,
               "requirements": ids, "integration_dependencies": sorted({i for q in rows if q["id"] in ids
                                                                        for i in q.get("integration_dependencies", [])}),
               "published": {q: sha for (s, l, q), sha in delivered.items() if (s, l) == (slot, side)}}
        if active and active.get("handoff"):
            return {**job, "launch": False, "workflow": active["id"], "state": "STAGED"}
        if not start or not ids:
            return {**job, "launch": False, "workflow": active["id"] if active else None}
        if active:
            if active["skills"]["sha256"] != wf.skill_manifest(root)["sha256"]:
                raise PolicyError("WORKFLOW_SKILL_VERSION_CHANGED")
            state = active
        else:
            member = {"id": "gh-" + slot, "modules": [module], "layer": side, "baseline": base}
            github = {"actor": actor["id"], "slot": slot, "branch": BRANCH}
            tasks = [dict(q, state=q["baseline_status"][side]) for q in choices.values()]
            state = wf.open_workflow(root, member, tasks, module, ids, github=github)
        return {**job, **_prepare(root, actor, state, module)}

    return fanout(members, one)


def export_patch(tree, base, paths):
    if not paths:
        raise PolicyError("GITHUB_EMPTY_PATCH")
    with tempfile.TemporaryDirectory(prefix="campus-index-") as temp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(temp) / "index"), GIT_LITERAL_PATHSPECS="1")
        git_run(tree, "read-tree", base, env=env)
        git_run(tree, "add", "-A", "--", *paths, env=env)
        return git_run(tree, "diff", "--cached", "--no-ext-diff", "--no-textconv",
                       "--binary", "--no-renames", "--full-index", base, env=env).stdout


def submit(root, actor, run, *, evidence=None, kind="feat", title=None, details=None):
    root = Path(root).resolve()
    check_checkout(root)
    path = wf.state_path(root, run)
    with wf.state_lock(path):
        status = dispatch_direct(root, run, "status", actor)
        state = wf.read(path)
        module = status["module"]
        item = state["modules"][module]
        if item["submission"]:
            return item["submission"]
        if state.get("handoff"):
            return state["handoff"]
        current = status["dispatch"]
        if not current or current["workflow"] != run or not current["session"]:
            raise PolicyError("GITHUB_ATTACHED_SINGLE_REQUIRED")
        if status["next"]["stage"] != "upload":
            raise PolicyError("WORKFLOW_NOT_READY_TO_UPLOAD")
        ids, proof, paths, patch = validated_patch(root, state, module, evidence)
        catalogue = {q["id"]: q for q in wf.read(root / "spec/requirements.json")["requirements"]}
        side = state["member"]["layer"]
        if any(catalogue[q]["module"] != module or side not in catalogue[q]["layers"]
               or catalogue[q].get("execution_owner", "member") != "member" for q in ids):
            raise PolicyError("REQUIREMENT_SCOPE_MISMATCH")
        caption = title or (catalogue[ids[0]]["title"] if len(ids) == 1 else module_for(load(root), module)["title"])
        text = message(kind, module, caption, details or [q + " " + catalogue[q]["title"] for q in ids], ids)
        checksum = item["checkpoints"]["regression"]["evidence_sha256"]
        text += f"Campus-Order: {run}\nCampus-Evidence: {checksum}\n"
        text += f"Campus-Batch: {state['base']}\nCampus-Slot: {state['github']['slot']}\n"
        receipt = {"id": run, "state": "STAGED", "actor": actor["login"], "message": text,
                   "requirements": ids, "paths": paths, "evidence": str(proof.resolve()),
                   "patch_sha256": wf.digest(patch), "evidence_sha256": checksum}
        state["handoff"] = receipt
        wf.event(state, "STAGE_FOR_OWNER", module=module, digest=receipt["patch_sha256"])
        wf.save(path, state)
        return receipt


def validated_patch(root, state, module, evidence):
    run = state["id"]
    item = state["modules"][module]
    if state["base"] != git(root, "rev-parse", "HEAD").decode().strip():
        raise PolicyError("GITHUB_BATCH_BASE_CHANGED")
    if wf.skill_manifest(root)["sha256"] != state["skills"]["sha256"]:
        raise PolicyError("WORKFLOW_SKILL_VERSION_CHANGED")
    tree = _checkout(root, state, module)
    ids = sorted(wf.active_ids(item))
    proof = Path(evidence) if evidence else tree / ".campus/tdd.local"
    wf.before_upload(root, run, module, tree, proof, ids)
    receipts = wf.read(proof)["requirements"]
    evidence_valid({"requirements": {q: receipts[q] for q in ids}}, ids, strict=True)
    paths = guard(tree, load(root), state["member"], module, state["base"])
    patch = export_patch(tree, state["base"], paths)
    wf.before_upload(root, run, module, tree, proof, ids)
    return ids, proof, paths, patch
