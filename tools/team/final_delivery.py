"""One local batch, six individually authenticated deliveries, no stored tokens."""
from pathlib import Path

import github_direct as direct
from github_identity import BRANCH, ORDER, REPO, read_team, select_team
from github_publish import publish
from policy import PolicyError, git
import workflow as wf

def _collect(root):
    base = git(root, "rev-parse", "HEAD").decode().strip()
    members = {m["slot"]: m for m in read_team(root)}
    jobs = {}
    for path in (root / ".campus/workflows").glob("gh-*/state.local"):
        state = wf.read(path)
        if not state.get("handoff") or state["base"] != base:
            continue
        binding = state["github"]
        slot = binding["slot"]
        if slot in jobs:
            raise PolicyError("DUPLICATE_BATCH_SLOT")
        member = state["member"]
        owner = members[slot]
        if (binding["branch"] != BRANCH or member["id"] != "gh-" + slot
                or member["modules"] != [owner["module"]] or list(state["modules"]) != member["modules"]
                or path != wf.state_path(root, state["id"]) or state["handoff"]["id"] != state["id"]):
            raise PolicyError("INVALID_FINAL_ORDER")
        jobs[slot] = state
    rows = []
    parent = base
    for slot in ORDER:
        owner = members[slot]
        row = dict(slot=slot, module=owner["module"], login=owner["login"], state="MISSING")
        if slot in jobs:
            job = jobs[slot]
            item = job["modules"][owner["module"]]
            staged = job["handoff"]
            row.update(state="STAGED", run=job["id"], author=staged["actor"], paths=staged["paths"],
                       patch_sha256=staged["patch_sha256"], message=staged["message"])
            if item["submission"]:
                receipt = item["submission"]
                if (any(r["state"] != "PUBLISHED" for r in rows)
                        or receipt["parent"] != parent or receipt["committer"] != owner["login"]
                        or receipt["patch_sha256"] != staged["patch_sha256"]):
                    raise PolicyError("BROKEN_FINAL_RECEIPT_CHAIN")
                row.update(state="PUBLISHED", commit=receipt["id"], url=receipt["url"])
                parent = receipt["id"]
        rows.append(row)
    ready = [r["slot"] for r in rows if r["state"] != "MISSING"]
    upcoming = next((r["slot"] for r in rows if r["state"] == "STAGED"), None)
    return dict(base=base, branch=BRANCH, order=list(ORDER), rows=rows, ready=ready,
                next=upcoming if len(ready) == len(ORDER) else None, expected_tip=parent), jobs


def queue(root):
    return _collect(Path(root).resolve())[0]


def unstage(root, actor, run):
    """Withdraw a local change before the first push only. Retain the test inputs."""
    root = Path(root).resolve()
    with wf.state_lock(root / ".campus/final.local"):
        info, jobs = _collect(root)
        if info["expected_tip"] != info["base"]:
            raise PolicyError("FINAL_BATCH_ALREADY_STARTED")
        direct.dispatch_direct(root, run, "status", actor)
        path = wf.state_path(root, run)
        with wf.state_lock(path):
            state = wf.read(path)
            if state.get("handoff") is None or state["github"]["slot"] not in jobs:
                raise PolicyError("ORDER_NOT_STAGED")
            state.pop("handoff")
            wf.event(state, "WITHDRAW_HANDOFF")
            wf.save(path, state)
    return {"workflow": run, "state": "WITHDRAWN"}


def _verify(root, state, owner, author):
    module = owner["module"]
    handoff = state["handoff"]
    slot = owner["slot"]
    if (not author or author["login"] != handoff["actor"]
            or (not author["coordinator"] and author["slot"] != slot)):
        raise PolicyError("GITHUB_AUTHOR_MISMATCH")
    ids, _, paths, patch = direct.validated_patch(root, state, module, handoff["evidence"])
    checksum = state["modules"][module]["checkpoints"]["regression"]["evidence_sha256"]
    suffix = (f"Requirements: {','.join(ids)}\nCampus-Order: {state['id']}\nCampus-Evidence: {checksum}\n"
              f"Campus-Batch: {state['base']}\nCampus-Slot: {slot}\n")
    if (ids != handoff["requirements"] or paths != handoff["paths"] or wf.digest(patch) != handoff["patch_sha256"]
            or checksum != handoff["evidence_sha256"] or not handoff["message"].endswith(suffix)):
        raise PolicyError("HANDOFF_CHANGED_AFTER_STAGING")
    return patch


def push(root, actor, slot):
    root = Path(root).resolve()
    direct.check_checkout(root)
    owner, = select_team(root, actor, False)
    if slot != owner["slot"]:
        raise PolicyError("ONLY_THE_ASSIGNED_GITHUB_ACCOUNT_CAN_PUSH")
    (root / ".campus").mkdir(exist_ok=True)
    with wf.state_lock(root / ".campus/final.local"):
        info, jobs = _collect(root)
        if len(info["ready"]) < len(ORDER):
            raise PolicyError("FINAL_BATCH_INCOMPLETE")
        state = jobs[slot]
        module = owner["module"]
        existing = state["modules"][module]["submission"]
        if existing:
            return existing
        if info["next"] != slot:
            raise PolicyError("FINAL_WAIT_FOR_" + info["next"].upper())
        people = read_team(root)
        authors = {m["id"]: m for m in people}
        # Catch changed or missing evidence for any slot before starting the batch.
        if info["expected_tip"] == info["base"]:
            for person in people:
                if person["slot"] != slot:
                    other = jobs[person["slot"]]
                    _verify(root, other, person, authors.get(other["github"]["actor"]))
        path = wf.state_path(root, state["id"])
        with wf.state_lock(path):
            state = wf.read(path)
            author = authors.get(state["github"]["actor"])
            patch = _verify(root, state, owner, author)
            packet = state["handoff"]
            sha = publish(root, base=info["base"], expected_tip=info["expected_tip"], patch=patch,
                          message=packet["message"], login=author["login"], user_id=author["id"], committer=owner)
            row = dict(id=sha, state="PUBLISHED", provider="github", branch=BRANCH, parent=info["expected_tip"],
                       url=f"https://github.com/{REPO}/commit/{sha}", actor=author["login"], committer=owner["login"],
                       requirements=packet["requirements"], patch_sha256=packet["patch_sha256"],
                       evidence_sha256=packet["evidence_sha256"])
            state["modules"][module]["submission"] = row
            wf.event(state, "GITHUB_PUSH", module=module, commit=sha, committer=owner["login"])
            wf.save(path, state)
            return row
