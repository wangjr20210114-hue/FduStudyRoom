import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/team'))
from github_identity import authenticate, read_team, select_team
from policy import PolicyError


REPO = 'wangjr20210114-hue/FduStudyRoom'
PUSH = {'full_name': REPO, 'permissions': {'push': True}}
TEAM = [
    {'slot': 'a', 'module': 'M01', 'login': 'wangjr20210114-hue', 'id': 233705592, 'coordinator': True},
    {'slot': 'b', 'module': 'M02', 'login': 'Zhangjiajin0522', 'id': 290009384, 'coordinator': False},
    {'slot': 'c', 'module': 'M03', 'login': 'QSTHB', 'id': 235005621, 'coordinator': False},
    {'slot': 'd', 'module': 'M04', 'login': 'Monthlyaway', 'id': 102352706, 'coordinator': False},
    {'slot': 'e', 'module': 'M05', 'login': 'xht03', 'id': 122265237, 'coordinator': False},
    {'slot': 'f', 'module': 'M06', 'login': 'YpuRbeaut14', 'id': 184973311, 'coordinator': False},
]


def response(data):
    return subprocess.CompletedProcess([], 0, stdout=json.dumps(data).encode())


class GitHubIdentityTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        process = patch('subprocess.run')
        self.run = process.start()
        self.addCleanup(process.stop)

    def test_six_logins_map_to_their_modules_and_self_by_default(self):
        self.assertEqual(TEAM, read_team(ROOT))
        for member in TEAM:
            with self.subTest(slot=member['slot']):
                user = {'login': member['login'].lower(), 'id': member['id']}
                self.run.side_effect = [response(user), response(PUSH)]
                identity = authenticate(ROOT)
                self.assertEqual(member, identity)
                self.assertEqual([member], select_team(ROOT, identity, False))

    def test_only_github_com_and_no_local_member_override(self):
        member = TEAM[1]
        self.run.side_effect = [response(member), response(PUSH)]
        read = Path.read_text

        def files(path, *args, **kwargs):
            if path == ROOT / '.campus/member.local':
                return json.dumps(TEAM[0])
            return read(path, *args, **kwargs)

        overrides = {'GH_HOST': 'other.invalid', 'GH_TOKEN': 'override', 'GITHUB_TOKEN': 'override',
                     'UNRELATED_AUTH_TOKEN': 'unrelated'}
        with patch.object(Path, 'read_text', files), patch.dict(os.environ, overrides):
            self.assertEqual(member, authenticate(ROOT))
        self.assertEqual(2, self.run.call_count)
        for call, endpoint in zip(self.run.call_args_list, ['user', 'repos/' + REPO]):
            self.assertEqual(['gh', 'api', '--hostname', 'github.com', endpoint], call.args[0])
            self.assertEqual('github.com', call.kwargs['env']['GH_HOST'])
            self.assertFalse(any(key.endswith('_TOKEN') for key in call.kwargs['env']))
            self.assertIs(subprocess.DEVNULL, call.kwargs['stdin'])
            self.assertGreater(call.kwargs['timeout'], 0)

    def test_login_and_integer_id_must_belong_to_the_same_member(self):
        for change in ({'id': TEAM[1]['id']}, {'login': 'unknown'}, {'id': str(TEAM[0]['id'])},
                       {'id': float(TEAM[0]['id'])}, {'login': None}):
            with self.subTest(change=change), self.assertRaises(PolicyError):
                self.run.side_effect = [response({**TEAM[0], **change}), response(PUSH)]
                authenticate(ROOT)

    def test_push_must_be_true_on_the_exact_repository(self):
        rejected = [{**PUSH, 'full_name': 'other/FduStudyRoom'}, {'full_name': REPO}]
        rejected.extend({**PUSH, 'permissions': {'push': v}} for v in (False, 'true', 1, None))
        for repo in rejected:
            with self.subTest(repo=repo), self.assertRaises(PolicyError):
                self.run.side_effect = [response(TEAM[0]), response(repo)]
                authenticate(ROOT)

    def test_gh_failures_do_not_disclose_output_or_fall_back(self):
        for error in (FileNotFoundError(), subprocess.TimeoutExpired('gh', 30),
                      subprocess.CompletedProcess([], 1, b'', b'secret'),
                      subprocess.CompletedProcess([], 0, b'secret'), response([])):
            with self.subTest(error=error):
                self.run.side_effect = [error]
                with self.assertRaises(PolicyError) as denied:
                    authenticate(ROOT)
                self.assertNotIn('secret', str(denied.exception))

    def test_only_coordinator_can_take_all_six(self):
        self.assertEqual(TEAM, select_team(ROOT, TEAM[0], True))
        for member in TEAM[1:]:
            with self.subTest(slot=member['slot']), self.assertRaises(PolicyError):
                select_team(ROOT, member, True)
        changes = [{field: value} for field, value in TEAM[0].items()]
        changes.extend([{'id': float(TEAM[1]['id'])}, {'coordinator': 0}])
        for change in changes:
            forged = {**TEAM[1], **change}
            with self.subTest(change=change), self.assertRaises(PolicyError):
                select_team(ROOT, forged, False)

    def test_changed_target_and_invalid_roster_are_rejected(self):
        manifest = json.loads((ROOT / 'spec/github-team.json').read_text(encoding='utf-8'))
        changes = [{'host': 'other.invalid'}, {'repo': 'other/FduStudyRoom'}, {'branch': 'main'},
                   {'members': TEAM[:-1]}, {'members': [TEAM[1], *TEAM[1:]]}]
        for field, value in TEAM[0].items():
            changes.append({'members': [TEAM[0], {**TEAM[1], field: value}, *TEAM[2:]]})
        changes.append({'members': [{**TEAM[0], 'id': 1234}, *TEAM[1:]]})
        for change in changes:
            with self.subTest(change=change), self.assertRaises(PolicyError):
                with patch.object(Path, 'read_text', return_value=json.dumps({**manifest, **change})):
                    read_team(ROOT)
