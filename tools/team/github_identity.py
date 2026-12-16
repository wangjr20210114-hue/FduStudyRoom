"""GitHub identity and module ownership for the six-person workflow."""
import json
import os
from pathlib import Path
import re
import subprocess

from policy import PolicyError


HOST = 'github.com'
REPO = 'wangjr20210114-hue/FduStudyRoom'
BRANCH = 'codex/final'
# SUP-04 -> IAM-07, IAM -> resources, then independent consuming modules.
ORDER = "fabcde"
REMOTE = f'https://{HOST}/{REPO}.git'

# Pin slot ownership independently of editable display names in the manifest.
_OWNER_IDS = (233705592, 290009384, 235005621, 102352706, 122265237, 184973311)


def read_team(root: Path) -> list[dict]:
    try:
        manifest = json.loads((root / 'spec/github-team.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise PolicyError('GITHUB_TEAM_INVALID') from None
    if not isinstance(manifest, dict) or (
        manifest.get('host'), manifest.get('repo'), manifest.get('branch')
    ) != (HOST, REPO, BRANCH):
        raise PolicyError('GITHUB_TARGET_REVIEW_REQUIRED')

    members = manifest.get('members')
    if not isinstance(members, list) or len(members) != len(_OWNER_IDS):
        raise PolicyError('GITHUB_TEAM_INVALID')
    logins = set()
    for index, member in enumerate(members):
        if not isinstance(member, dict) or set(member) != {'slot', 'module', 'login', 'id', 'coordinator'}:
            raise PolicyError('GITHUB_TEAM_INVALID')
        login = member['login']
        if (member['slot'] != 'abcdef'[index] or member['module'] != f'M{index + 1:02}'
                or type(member['id']) is not int or member['id'] != _OWNER_IDS[index]
                or member['coordinator'] is not (index == 0)
                or not isinstance(login, str) or not re.fullmatch('[a-zA-Z0-9-]{1,39}', login)
                or login.lower() in logins):
            raise PolicyError('GITHUB_TEAM_INVALID')
        logins.add(login.lower())
    return members


def _api(root: Path, endpoint: str) -> dict:
    # Use the active github.com account in gh, never a caller-supplied token.
    env = {k: v for k, v in os.environ.items() if not k.upper().endswith('_TOKEN')}
    env.update(GH_HOST=HOST, GH_PROMPT_DISABLED='1')
    try:
        result = subprocess.run(
            ['gh', 'api', '--hostname', HOST, endpoint], cwd=root, env=env,
            stdin=subprocess.DEVNULL, capture_output=True, timeout=30,
        )
    except FileNotFoundError:
        raise PolicyError('GITHUB_CLI_REQUIRED') from None
    except (OSError, subprocess.TimeoutExpired):
        raise PolicyError('GITHUB_API_UNAVAILABLE') from None
    if result.returncode:
        raise PolicyError('GITHUB_API_FAILED: check gh auth status --hostname github.com')
    try:
        data = json.loads(result.stdout)
    except ValueError:
        raise PolicyError('GITHUB_RESPONSE_INVALID') from None
    if not isinstance(data, dict):
        raise PolicyError('GITHUB_RESPONSE_INVALID')
    return data


def authenticate(root: Path) -> dict:
    members = read_team(root)
    user = _api(root, 'user')
    login = user.get('login')
    if type(user.get('id')) is not int or not isinstance(login, str) or not login.isascii():
        raise PolicyError('GITHUB_IDENTITY_INVALID')
    member = next((m for m in members if m['id'] == user['id'] and m['login'].lower() == login.lower()), None)
    if not member:
        raise PolicyError('GITHUB_MEMBER_NOT_REGISTERED')

    repo = _api(root, 'repos/' + REPO)
    permissions = repo.get('permissions')
    if (repo.get('full_name') != REPO or not isinstance(permissions, dict)
            or permissions.get('push') is not True):
        raise PolicyError('GITHUB_PUSH_PERMISSION_REQUIRED')
    return member


def select_team(root: Path, identity: dict, all_members: bool) -> list[dict]:
    """Choose the scope of a previously authenticated identity."""
    members = read_team(root)
    # Equality alone accepts floats as integer IDs and 0/1 as boolean roles.
    if (not isinstance(identity, dict) or type(identity.get('id')) is not int
            or type(identity.get('coordinator')) is not bool):
        raise PolicyError('GITHUB_IDENTITY_INVALID')
    member = next((m for m in members if m == identity), None)
    if not member:
        raise PolicyError('GITHUB_IDENTITY_INVALID')
    if all_members and not member['coordinator']:
        raise PolicyError('GITHUB_COORDINATOR_REQUIRED')
    return members if all_members else [member]
