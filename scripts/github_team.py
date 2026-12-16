#!/usr/bin/env python3
"""Authenticated Global/Single entry point for the shared development branch."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/team"))
import github_direct as direct
import final_delivery
from github_identity import BRANCH, REMOTE, REPO, authenticate, select_team
from github_publish import AUTH, REF, transport_env
from policy import PolicyError, git, git_run
import workflow as wf


def synchronize(root):
    """Only fast-forward the clean coordinator checkout between rounds."""
    direct.check_checkout(root)
    if any(direct.pending_orders(root)):
        return
    git_run(root, *AUTH, "fetch", "--no-tags", "--no-recurse-submodules", REMOTE, REF,
            env=transport_env(), timeout=120)
    tip = git(root, "rev-parse", "--verify", "FETCH_HEAD^{commit}").decode().strip()
    if git_run(root, "merge-base", "--is-ancestor", "HEAD", tip, check=False).returncode:
        raise PolicyError("GITHUB_BRANCH_DIVERGED_REQUIRES_HUMAN")
    if git(root, "rev-parse", "HEAD").decode().strip() != tip:
        git(root, "merge", "--ff-only", tip)
        # Re-enter through the new engine and account mapping before assigning work.
        os.execv(sys.executable, [sys.executable, "-B", str(Path(__file__).resolve()), *sys.argv[1:]])


def execute(args):
    actor = authenticate(ROOT)
    if args.command == "queue":
        return {**final_delivery.queue(ROOT), "authenticated": actor["login"]}
    if args.command == "push":
        return final_delivery.push(ROOT, actor, args.slot)
    if args.command == "unstage":
        return final_delivery.unstage(ROOT, actor, args.run)
    if args.command == "prepare":
        from join import development_tools
        direct.check_checkout(ROOT)
        development_tools(ROOT, direct=True)
        return {"actor": actor["login"], "environment": "ready", "branch": BRANCH}
    if args.command in ("plan", "start"):
        select_team(ROOT, actor, args.all)
        if args.command == "start":
            synchronize(ROOT)
        ids = [value.strip() for value in args.requirements.split(",")] if args.requirements is not None else None
        jobs = direct.batch(ROOT, actor, all_members=args.all, layer=args.layer,
                            requirements=ids, start=args.command == "start")
        return {"repo": REPO, "branch": BRANCH, "actor": actor["login"], "jobs": jobs}
    if args.command in ("stage", "submit"):
        return direct.submit(ROOT, actor, args.run, evidence=args.evidence, kind=args.type,
                             title=args.summary, details=args.detail)
    result = direct.dispatch_direct(ROOT, args.run, args.command, actor,
                                    getattr(args, "ticket", None), getattr(args, "session", None))
    if args.command == "status":
        state = wf.read(wf.state_path(ROOT, args.run))
        item = state["modules"][result["module"]]
        result.update(receipt=item["submission"] or state.get("handoff"), checkpoints=list(item["checkpoints"]))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare")
    commands.add_parser("queue")
    commands.add_parser("push").add_argument("--slot", choices=list(final_delivery.ORDER), required=True)
    commands.add_parser("unstage").add_argument("--run", required=True)
    for name in ("plan", "start"):
        sub = commands.add_parser(name)
        sub.add_argument("--all", action="store_true", help="Coordinator only, slots a to f")
        sub.add_argument("--layer", choices=["backend", "frontend"])
        sub.add_argument("--requirements", help="Personal scope, comma-separated requirement IDs")
    for name in ("status", "attach", "release", "stage", "submit"):
        sub = commands.add_parser(name)
        sub.add_argument("--run", required=True)
        if name in ("attach", "release"):
            sub.add_argument("--ticket", required=True)
        if name == "attach":
            sub.add_argument("--session", required=True)
        if name in ("stage", "submit"):
            sub.add_argument("--evidence")
            sub.add_argument("--type", default="feat")
            sub.add_argument("--summary")
            sub.add_argument("--detail", action="append")
    try:
        result = execute(parser.parse_args())
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if any("error" in row for row in result.get("jobs", [])):
            return 1
    except (OSError, ValueError, KeyError, RuntimeError, sqlite3.Error, subprocess.SubprocessError) as error:
        parser.exit(1, str(error) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
