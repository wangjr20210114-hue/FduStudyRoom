"""Reserve one member worktree and reconnect it to its Codex child session."""
import argparse
import json
import sqlite3
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path


def fanout(jobs, worker):
    """Run independent member jobs concurrently, returning results in input order."""
    if not isinstance(jobs, list):
        raise ValueError("调度任务必须是列表")
    available = set("abcdef")
    for job in jobs:
        slot = job.get("slot") if isinstance(job, dict) else None
        if not isinstance(slot, str) or slot not in available:
            raise ValueError("调度成员必须是 a 至 f 且不能重复")
        available.remove(slot)

    def invoke(job):
        slot = job["slot"]
        try:
            return worker(job)
        except Exception as error:
            return {"slot": slot, "error": str(error)}

    with ThreadPoolExecutor(max_workers=6) as pool:
        return list(pool.map(invoke, jobs))


def _workflow(root, run):
    tools = root / "tools/team"
    if tools.is_dir() and str(tools) not in sys.path:
        sys.path.insert(0, str(tools))
    from workflow import state_path

    state = json.loads(state_path(root, run).read_text(encoding="utf-8"))
    member = state["member"]
    if (state["id"] != run or member["layer"] not in ("backend", "frontend")
            or len(member["modules"]) != 1):
        raise ValueError("工作单与本机成员不匹配")
    return state


def dispatch(root, run, action, ticket=None, session=None):
    root = root.resolve()
    state = _workflow(root, run)
    if "github" in state:
        raise ValueError("GitHub 工作单必须使用已认证的调度入口")
    binding = json.loads((root / ".campus/member.local").read_text(encoding="utf-8-sig"))
    if state["member"]["id"] != binding["identity"]:
        raise ValueError("工作单与本机成员不匹配")
    return _dispatch(root, state, action, ticket, session)


def dispatch_direct(root, run, action, identity, ticket=None, session=None):
    """Dispatch a GitHub workflow for the caller authenticated by the project CLI."""
    root = root.resolve()
    state = _workflow(root, run)
    from github_identity import BRANCH, select_team

    github = state.get("github")
    if not isinstance(github, dict) or github.get("branch") != BRANCH or not isinstance(identity, dict):
        raise ValueError("GitHub 工作单或身份无效")
    slot = github.get("slot")
    permitted = select_team(root, identity, all_members=slot != identity.get("slot"))
    owner = next((m for m in permitted if m["slot"] == slot), None)
    member = state["member"]
    if (not owner or type(github.get("actor")) is not int or github["actor"] != identity["id"]
            or member["id"] != f"gh-{slot}" or member["modules"] != [owner["module"]]
            or set(state["modules"]) != {owner["module"]}):
        raise ValueError("GitHub 工作单与成员分工不匹配")
    return _dispatch(root, state, action, ticket, session)


def _ticket_actor(db, ticket):
    # Keep legacy sessions and closed tables readable by the original buffer CLI.
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='github_actors'").fetchone():
        row = db.execute("SELECT actor FROM github_actors WHERE ticket=?", (ticket,)).fetchone()
        if row:
            return row[0]
    return None


def _dispatch(root, state, action, ticket, session):
    from workflow import STAGES, next_action

    run, member = state["id"], state["member"]
    module, = member["modules"]
    item = state["modules"][module]
    next_step = next_action(state, module)
    result = dict(workflow=run, member=member["id"], module=module, layer=member["layer"],
                  project=str(root), worktree=item["worktree"], requirements=item["targets"], next=next_step)
    key = (member["id"], module, member["layer"])
    actor = state.get("github", {}).get("actor")
    database = root / ".campus/global-sessions.sqlite3"

    def lookup(db):
        row = db.execute("SELECT workflow,ticket,session FROM sessions WHERE member=? AND module=? AND layer=?",
                         key).fetchone()
        if row and _ticket_actor(db, row[1]) != actor:
            raise ValueError("该成员、模块和层已由其他操作者预留")
        return row

    if action == "status":
        current = previous = None
        if database.exists():
            with closing(sqlite3.connect(database.as_uri()+"?mode=ro",uri=True,timeout=10)) as db:
                db.execute("BEGIN")
                tables = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "sessions" in tables:
                    active = lookup(db)
                    if active:
                        current = dict(zip(("workflow","ticket","session"),active))
                if "closed" in tables:
                    last = db.execute("SELECT session,ended,ticket FROM closed WHERE workflow=? ORDER BY rowid DESC LIMIT 1",
                                      (run,)).fetchone()
                    if last and _ticket_actor(db, last[2]) == actor:
                        previous = dict(session=last[0], ended=last[1])
        return dict(result,dispatch=current,last_closed=previous)
    with closing(sqlite3.connect(database, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS sessions (
            member TEXT, module TEXT, layer TEXT, workflow TEXT NOT NULL, ticket TEXT NOT NULL,
            session TEXT, PRIMARY KEY (member,module,layer))""")
        row = lookup(db)
        if action == "reserve" and row is None:
            if next_step["stage"] not in (*STAGES,"upload"):
                return dict(result,launch=False,dispatch=None)
            ticket = uuid.uuid4().hex
            db.execute("INSERT INTO sessions VALUES (?,?,?,?,?,NULL)",(*key,run,ticket))
            if actor is not None:
                db.execute("CREATE TABLE IF NOT EXISTS github_actors (ticket TEXT PRIMARY KEY, actor INTEGER NOT NULL)")
                db.execute("INSERT INTO github_actors VALUES (?,?)", (ticket, actor))
            return dict(result,launch=True,ticket=ticket)
        if action == "reserve":
            current = dict(zip(("workflow","ticket","session"),row)) if row else None
            return dict(result,launch=False,dispatch=current)
        if not row or row[:2] != (run,ticket):
            raise ValueError("调度编号已过期，请重新读取当前工作单")
        if action == "attach":
            if (not isinstance(session, str) or not session.strip() or len(session) > 256
                    or not session.isprintable() or row[2] not in (None, session)):
                raise ValueError("会话标识无效或与原会话冲突")
            # BEGIN IMMEDIATE serializes this check with attach/release across all dispatchers.
            if row[2] is None and db.execute("SELECT 1 FROM sessions WHERE session=?", (session,)).fetchone():
                raise ValueError("会话已挂接到其他工作单")
            db.execute("UPDATE sessions SET session=? WHERE member=? AND module=? AND layer=?", (session,*key))
        elif action == "release":
            db.execute("""CREATE TABLE IF NOT EXISTS closed (
                ticket TEXT PRIMARY KEY, workflow TEXT NOT NULL, session TEXT, ended TEXT DEFAULT CURRENT_TIMESTAMP)""")
            db.execute("INSERT INTO closed (ticket,workflow,session) VALUES (?,?,?)",(ticket,run,row[2]))
            db.execute("DELETE FROM sessions WHERE member=? AND module=? AND layer=?",key)
        else:
            raise ValueError("未知调度操作")
        return dict(result,action=action,session=session or row[2])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("project",type=Path)
    parser.add_argument("workflow")
    actions = parser.add_subparsers(dest="action",required=True)
    for name in ("status","reserve","attach","release"):
        sub = actions.add_parser(name)
        if name in ("attach","release"):
            sub.add_argument("ticket")
        if name == "attach":
            sub.add_argument("session")
    args = parser.parse_args()
    try:
        result = dispatch(args.project,args.workflow,args.action,getattr(args,"ticket",None),getattr(args,"session",None))
        print(json.dumps(result,ensure_ascii=False))
    except (OSError,RuntimeError,ValueError,KeyError,sqlite3.Error) as error:
        parser.exit(1,str(error)+"\n")
