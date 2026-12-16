#!/usr/bin/env python3
"""Gate the Huawei job on the last six consecutive codex/final deliveries."""
import argparse
import json
import os
from pathlib import Path
import re
from subprocess import run, SubprocessError
import sys
from typing import NamedTuple
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/team"))
from github_identity import BRANCH, ORDER, REPO, read_team
from policy import git


class Commit(NamedTuple):
    sha: str
    parent: str
    author: str
    committer: str
    message: str


def identity(member):
    return "{login} <{id}+{login}@users.noreply.github.com>".format(**member)


def valid_trailers(message, member, base, catalogue):
    body, _, trailers = message.replace("\r\n", "\n").rstrip("\n").rpartition("\n\n")
    if not body or re.search(r"^(?:Campus-|Requirements:)", body, re.MULTILINE):
        return False
    fields = {}
    for line in trailers.split("\n"):
        key, sep, value = line.partition(": ")
        if not sep or key in fields:
            return False
        fields[key] = value
    slot = member["slot"]
    if (len(fields) != 5 or fields.get("Campus-Batch") != base or fields.get("Campus-Slot") != slot
            or not re.fullmatch("[0-9a-f]{64}", fields.get("Campus-Evidence", ""))):
        return False
    order = re.fullmatch(rf"gh-{slot}-(frontend|backend)-{base[:12]}-s[0-9a-f]{{12}}",
                         fields.get("Campus-Order", ""))
    ids = fields.get("Requirements", "").split(",")
    return bool(order and len(ids) == len(set(ids)) and all(
        q in catalogue and catalogue[q]["module"] == member["module"] and order[1] in catalogue[q]["layers"]
        for q in ids
    ))


def verified_push(sha, member):
    query = urlencode(dict(event="push", branch=BRANCH, head_sha=sha, per_page=10))
    endpoint = f"repos/{REPO}/actions/workflows/ci.yml/runs?{query}"
    try:
        response = run(["gh", "api", "--hostname", "github.com", endpoint],
                       check=True, capture_output=True, timeout=30)
        runs = json.loads(response.stdout)["workflow_runs"]
        if not isinstance(runs, list):
            raise ValueError
        for record in runs:
            actor = record.get("actor") or {}
            if (record.get("event") == "push" and record.get("head_branch") == BRANCH
                    and record.get("head_sha") == sha and actor.get("id") == member["id"]
                    and actor.get("login", "").lower() == member["login"].lower()):
                return True
    except (SubprocessError, OSError, ValueError, KeyError, TypeError, AttributeError):
        raise RuntimeError("Cannot query GitHub Actions push history. Please retry this run.") from None
    print(f"No matching push run for slot {member['slot']} at {sha}.")
    return False


def ready(root, event, *, verify_pushers=False):
    members = {m["slot"]: m for m in read_team(root)}
    # The current event authenticates the last push. Query earlier actors only
    # after all local checks pass so partial batches require no API requests.
    last = members[ORDER[-1]]
    if (event.get("GITHUB_ACTOR", "").lower() != last["login"].lower()
            or event.get("GITHUB_ACTOR_ID") != str(last["id"])):
        return False
    log = git(root, "log", "--first-parent", f"-{len(ORDER)}", "-z",
              "--format=%H%n%P%n%an <%ae>%n%cn <%ce>%n%B", "HEAD")
    entries = log.decode("utf-8").removesuffix("\0").split("\0")
    if len(entries) != len(ORDER):
        return False
    commits = [Commit(*entry.split("\n", 4)) for entry in reversed(entries)]
    base = commits[0].parent
    if (not re.fullmatch("[0-9a-f]{40}", base) or event.get("GITHUB_SHA") != commits[-1].sha
            or event.get("PREVIOUS_COMMIT") != commits[-1].parent):
        return False
    data = json.loads((root / "spec/requirements.json").read_text(encoding="utf-8"))
    catalogue = {q["id"]: q for q in data["requirements"]}
    leader = identity(next(m for m in members.values() if m["coordinator"]))
    previous = base
    for slot, commit in zip(ORDER, commits):
        member = members[slot]
        owner = identity(member)
        # %P contains every parent. Exact equality also excludes merges.
        if (commit.parent != previous or commit.committer != owner or commit.author not in (leader, owner)
                or not valid_trailers(commit.message, member, base, catalogue)):
            return False
        previous = commit.sha
    if verify_pushers:
        return all(verified_push(commit.sha, members[slot]) for slot, commit in zip(ORDER[:-1], commits))
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-pushers", action="store_true")
    args = parser.parse_args()
    try:
        result = ready(Path.cwd(), os.environ, verify_pushers=args.verify_pushers)
    except RuntimeError as error:
        sys.exit(str(error))
    except (KeyError, TypeError, ValueError, OSError):
        result = False
    print("Six deliveries verified." if result else "No complete delivery batch. Skipping Huawei deployment.")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"ready={str(result).lower()}", file=output)
