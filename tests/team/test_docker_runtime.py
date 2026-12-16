"""Windows host and WSL routing. These tests don't start an engine."""
import tempfile
from types import SimpleNamespace
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/team'))
import environment as env
from policy import PolicyError


WSL = ['wsl.exe', '-d', 'CampusStudyRoom', '--exec', 'docker']


class WindowsDocker(unittest.TestCase):
    def setUp(self):
        self.native = None
        self.native_ready = True
        self.distros = ['Ubuntu', 'CampusStudyRoom']
        self.calls = []
        self.start_patch(patch.object(env, 'os', SimpleNamespace(name='nt', environ={})))
        self.start_patch(patch.object(env, '_hold_wsl'))
        self.start_patch(patch.object(env.shutil, 'which', side_effect=lambda name:
            self.native if name == 'docker' else 'wsl.exe'))
        self.start_patch(patch.object(env.subprocess, 'run', side_effect=self.run_cli))
        for name in ('_windows_docker', '_drive_mount'):
            function = getattr(env, name, None)
            if function:
                function.cache_clear()
                self.addCleanup(function.cache_clear)

    def start_patch(self, change):
        change.start()
        self.addCleanup(change.stop)

    def run_cli(self, args, **kwargs):
        self.calls.append(args)
        if '--list' in args:
            output = '\r\n'.join(self.distros).encode('utf-16-le')
        elif 'wslpath' in args:
            output = b'/custom/c/\n'
        elif args[0] == self.native and not self.native_ready:
            return subprocess.CompletedProcess(args, 1, b'', b'not running')
        elif 'info' in args:
            output = b'linux 29.1.3\n'
        elif 'compose' in args:
            output = b'2.40.3\n'
        else:
            self.fail(str(args))
        return subprocess.CompletedProcess(args, 0, output, b'')

    def test_drive_checkout_finds_project_wsl_without_desktop(self):
        try:
            actual = env.docker(r'C:\team folder\demo')
        except PolicyError as error:
            self.fail('Working WSL must be reused: ' + str(error))
        self.assertEqual(WSL, actual)
        self.assertTrue(any('compose' in c for c in self.calls))
        self.assertFalse(any('Ubuntu' in c for c in self.calls))

    def test_stopped_desktop_falls_back_and_native_has_priority_when_healthy(self):
        self.native = r'C:\Program Files\Docker\docker.exe'
        self.native_ready = False
        self.assertEqual(WSL, env.docker(r'C:\team'))
        env._windows_docker.cache_clear()
        self.native_ready = True
        self.assertEqual([self.native], env.docker(r'C:\team'))

    def test_ambiguous_distro_does_not_guess_or_start_other_projects(self):
        self.distros = ['Ubuntu', 'Debian', 'docker-desktop']
        with self.assertRaisesRegex(PolicyError, 'CAMPUS_WSL_DISTRO'):
            env.docker(r'C:\team')
        self.assertFalse(any('--exec' in c for c in self.calls))
        env.os.environ['CAMPUS_WSL_DISTRO'] = 'Debian'
        self.assertEqual('Debian', env.docker(r'C:\team')[2])

    def test_explicit_context_is_never_silently_replaced(self):
        env.os.environ['DOCKER_CONTEXT'] = 'my-engine'
        with self.assertRaisesRegex(PolicyError, 'DOCKER_CONTEXT'):
            env.docker(r'C:\team')
        self.assertEqual([], self.calls)

    def test_single_user_distro_and_spaces_in_drive_mount(self):
        self.distros = ['Ubuntu', 'docker-desktop-data']
        dc = env.docker(r'C:\team')
        self.assertEqual('Ubuntu', dc[2])
        self.assertEqual('/custom/c/课程 组/frontend', env.docker_path(r'C:\课程 组\frontend', dc))
        self.assertEqual('/custom/c/other', env.docker_path(r'C:\other', dc))
        self.assertEqual(1, sum('wslpath' in c for c in self.calls))

    def test_unsupported_or_cross_distribution_mount_is_rejected(self):
        for path in [r'\\server\share\test', r'\\wsl.localhost\Other\tmp']:
            with self.assertRaisesRegex(PolicyError, 'WSL_PATH'):
                env.docker_path(path, WSL)

    def test_container_project_is_based_on_engine_path(self):
        member = {'id': 'a', 'layer': 'frontend'}
        name = env.sandbox_project(r'C:\team', member, 'M01', 'f'*40, dc=WSL)
        import hashlib
        key = hashlib.sha256(b'/custom/c/team').hexdigest()[:8]
        self.assertEqual('fdu-'+key+'-a-frontend-m01-ffffffff', name)

    def test_engine_unavailable_does_not_claim_readiness(self):
        with patch.object(env, '_probe', side_effect=['CampusStudyRoom', 'linux 29.1.3', '']):
            with self.assertRaisesRegex(PolicyError, 'WSL_DOCKER_NOT_READY'):
                env.docker('C:/workspace')

    def test_unavailable_drive_cannot_be_guessed(self):
        with patch.object(env, '_probe', return_value=''):
            with self.assertRaisesRegex(PolicyError, 'WSL_PATH_UNAVAILABLE'):
                env.docker_path('D:/project', WSL)

    def test_windows_provider_is_pinned_within_command(self):
        self.assertEqual(WSL, env.docker('C:/project'))
        count = len(self.calls)
        self.assertEqual(WSL, env.docker('C:/project/module'))
        self.assertEqual(count, len(self.calls))


class ServiceLifetime(unittest.TestCase):
    def test_repeated_start_keeps_one_waiter_for_current_container(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(env, 'run', return_value='a'*64), \
                patch.object(subprocess, 'CREATE_NO_WINDOW', 0, create=True), \
                patch.object(subprocess, 'Popen', return_value=SimpleNamespace(pid=300)) as spawn, \
                patch.object(env, 'process_stamp', return_value='stamp') as stamp:
            for _ in range(2):
                env._watch_wsl_service(WSL, ['compose'], 'runner', Path(folder))
            self.assertEqual(1, spawn.call_count)
            self.assertEqual(WSL+['wait', 'a'*64], spawn.call_args.args[0])
            stamp.return_value = None
            env._watch_wsl_service(WSL, ['compose'], 'runner', Path(folder))
            self.assertEqual(2, spawn.call_count)


if __name__ == '__main__':
    unittest.main()
