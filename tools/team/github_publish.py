"""Publish a validated member patch on the shared GitHub branch."""
import os
import re
import tempfile
import urllib.request
from urllib.parse import urlsplit
from functools import partial
from pathlib import Path

from github_identity import BRANCH, HOST, REMOTE
from policy import PolicyError, git_run

REF = "refs/heads/" + BRANCH
MAX_ATTEMPTS = 6
AUTH = ("-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
        "-c", "http.followRedirects=false")
RECEIPT_FORMAT = "%P%x00%an <%ae>%x00%cn <%ce>%x00%B"


def _fetch(run):
    fetched = run(*AUTH, "fetch", "--no-tags", "--no-recurse-submodules", REMOTE, REF, check=False)
    if fetched.returncode:
        raise PolicyError("GITHUB_FETCH_FAILED: check gh login and access to " + REF)
    return run("rev-parse", "--verify", "FETCH_HEAD^{commit}").stdout.decode().strip()


def _delta(run, before, after):
    # Raw entries carry exact old/new blob IDs, modes and paths, including deletes.
    return run("diff-tree", "-r", "-z", "--raw", "--no-renames", before, after).stdout


def _apply(run, parent, patch):
    run("read-tree", parent)
    result = run("apply", "--cached", "--whitespace=nowarn", "--", input=patch, check=False)
    if result.returncode:
        raise PolicyError("GITHUB_PATCH_CONFLICT_REQUIRES_HUMAN")
    tree = run("write-tree").stdout.decode().strip()
    return tree, _delta(run, parent, tree)


def _check_overlap(run, base, tip, delta, identity, message):
    # Check history, not just the tip tree. Even a reverted edit needs review.
    paths = delta.decode("utf-8").split("\0")[1::2]
    last = run("log", "--first-parent", "-1", "--format=format:%H%x00" + RECEIPT_FORMAT,
               base + ".." + tip, "--", *paths).stdout
    if not last:
        return None
    commit, parent, author, committer, body = last.decode("utf-8").split("\0", 4)
    if (author == committer == identity and body == message and " " not in parent
            and _delta(run, parent, commit) == delta):
        return commit
    raise PolicyError("GITHUB_PATH_CONFLICT_REQUIRES_HUMAN")


def _ordered_receipt(run, tip, parent, author, committer, message, delta):
    # A retry may find a successful push whose response was lost. Only the
    # current head, with exactly one parent and the full receipt, counts.
    actual = run("show", "-s", "--format=format:" + RECEIPT_FORMAT, tip).stdout
    expected = "\0".join((parent, author, committer, message)).encode()
    if actual != expected or _delta(run, parent, tip) != delta:
        raise PolicyError("GITHUB_EXPECTED_TIP_MISMATCH")
    return tip


def _deliver(run, base, patch, message, author, committer, expected_tip):
    tip = _fetch(run)
    if run("merge-base", "--is-ancestor", base, expected_tip or tip, check=False).returncode:
        raise PolicyError("GITHUB_BASE_NOT_ANCESTOR")
    original, delta = _apply(run, base, patch)
    if not delta:
        raise PolicyError("GITHUB_EMPTY_PATCH")
    if expected_tip is not None and tip != expected_tip:
        return _ordered_receipt(run, tip, expected_tip, author, committer, message, delta)

    for _ in range(MAX_ATTEMPTS):
        tree = original
        if tip != base:
            existing = _check_overlap(run, base, tip, delta, author, message)
            if existing:
                if expected_tip is not None:
                    raise PolicyError("GITHUB_PATH_CONFLICT_REQUIRES_HUMAN")
                return existing
            tree, replayed = _apply(run, tip, patch)
            if replayed != delta:
                raise PolicyError("GITHUB_PATCH_CONFLICT_REQUIRES_HUMAN")
        commit = run("commit-tree", tree, "-p", tip, input=message.encode()).stdout.decode().strip()
        pushed = run(*AUTH, "push", "--porcelain", REMOTE, commit + ":" + REF, check=False)
        # A lost response can mask a successful push. Another member may already
        # have advanced the branch by the time we read it back.
        current = _fetch(run)
        if expected_tip is not None:
            if current != expected_tip:
                return _ordered_receipt(run, current, expected_tip, author, committer, message, delta)
        elif current == commit or not run("merge-base", "--is-ancestor", commit, current, check=False).returncode:
            return commit
        if not pushed.returncode:
            raise PolicyError("GITHUB_PUSH_NOT_VERIFIED")
        stale = (b"(fetch first)", b"(non-fast-forward)", b"(failed to update ref)",
                 b"(incorrect old value provided)")
        if current == tip or not any(reason in pushed.stdout for reason in stale):
            raise PolicyError("GITHUB_PUSH_FAILED: check gh login and write access to " + REF)
        if run("merge-base", "--is-ancestor", tip, current, check=False).returncode:
            raise PolicyError("GITHUB_BRANCH_REWRITTEN_REQUIRES_HUMAN")
        tip = current
    raise PolicyError("GITHUB_RETRY_LIMIT: shared branch advanced repeatedly, retry the same submission")


def transport_env():
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")
           and not k.upper().endswith("_TOKEN") and k.upper() != "SSH_ASKPASS"}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_LITERAL_PATHSPECS="1",
               GIT_TERMINAL_PROMPT="0", GH_HOST=HOST, GH_PROMPT_DISABLED="1", LC_ALL="C")
    # Git for Windows does not automatically use the current Windows system proxy.
    if not any(k.upper() in ("HTTPS_PROXY", "ALL_PROXY") for k in env):
        proxy = urllib.request.getproxies().get("https", "")
        address = urlsplit(proxy)
        if (address.scheme in ("http", "https", "socks5", "socks5h")
                and address.hostname in ("127.0.0.1", "::1", "localhost")
                and address.username is None and address.password is None):
            env["HTTPS_PROXY"] = proxy
    return env


def publish(root: Path, *, base: str, patch: bytes, message: str, login: str, user_id: int,
            committer: dict | None = None, expected_tip: str | None = None) -> str:
    """Publish as the author, optionally with a verified signer and a fixed parent."""
    if not re.fullmatch("[0-9a-f]{40}", base):
        raise PolicyError("INVALID_BASE_COMMIT")
    if (committer is None) != (expected_tip is None):
        raise PolicyError("GITHUB_COMMITTER_AND_EXPECTED_TIP_REQUIRED")
    if expected_tip is not None and (not isinstance(expected_tip, str)
                                    or not re.fullmatch("[0-9a-f]{40}", expected_tip)):
        raise PolicyError("GITHUB_INVALID_EXPECTED_TIP")
    if committer is not None and (not isinstance(committer, dict)
                                 or not isinstance(committer.get("login"), str)
                                 or not re.fullmatch("[A-Za-z0-9-]{1,39}", committer["login"])
                                 or type(committer.get("id")) is not int or committer["id"] <= 0):
        raise PolicyError("GITHUB_COMMITTER_INVALID")
    if not patch:
        raise PolicyError("GITHUB_EMPTY_PATCH")
    email = f"{user_id}+{login}@users.noreply.github.com"
    signer = committer["login"] if committer else login
    signer_email = f"{committer['id']}+{signer}@users.noreply.github.com" if committer else email
    # A private bare repository keeps FETCH_HEAD, the index and local refs
    # isolated. Inherited Git config could redirect the fixed URL or helper.
    env = transport_env()
    env.update(GIT_AUTHOR_NAME=login, GIT_AUTHOR_EMAIL=email,
               GIT_COMMITTER_NAME=signer, GIT_COMMITTER_EMAIL=signer_email)
    objects = git_run(root, "rev-parse", "--path-format=absolute", "--git-path", "objects",
                      env=env, timeout=30).stdout
    with tempfile.TemporaryDirectory(prefix="six-publish-") as folder:
        repo = Path(folder)
        run = partial(git_run, repo, env=env, timeout=120)
        run("init", "--bare", "--template=")
        (repo / "objects/info/alternates").write_bytes(objects)
        return _deliver(run, base, patch, message.rstrip("\n") + "\n",
                        f"{login} <{email}>", f"{signer} <{signer_email}>", expected_tip)
