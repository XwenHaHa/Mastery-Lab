"""Run isolated P2.1 browser acceptance without touching user services or data."""
from __future__ import annotations

import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.request import urlopen


def self_test():
    class IsolationContract(unittest.TestCase):
        def test_failure_closes_owned_descendants_not_unrelated_process(self):
            output = Path(tempfile.mkdtemp(prefix='p21-wrapper-contract-'))
            with socket.socket() as reservation:
                reservation.bind(('127.0.0.1', 0))
                port = reservation.getsockname()[1]
            flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
            unrelated = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], creationflags=flags)
            try:
                with self.assertRaisesRegex(RuntimeError, 'injected failure'):
                    with IsolatedProcesses(output) as processes:
                        child = processes.start('descendant', [sys.executable, '-m', 'http.server', str(port), '--bind', '127.0.0.1'], output, os.environ.copy())
                        deadline = time.monotonic() + 15
                        while True:
                            try:
                                with urlopen(f'http://127.0.0.1:{port}', timeout=1) as response:
                                    self.assertEqual(response.status, 200)
                                break
                            except OSError:
                                if time.monotonic() > deadline:
                                    self.fail('Owned HTTP descendant did not start')
                                time.sleep(0.1)
                        raise RuntimeError('injected failure')
                self.assertIsNotNone(child.poll())
                self.assertTrue(wait_port_closed(port)[0])
                if os.name == 'nt':
                    self.assertEqual(processes.job_counts['activeAfterCleanup'], 0)
                self.assertIsNone(unrelated.poll(), 'Cleanup touched a non-owned process')
                self.assertTrue((output / 'descendant.log').is_file())
            finally:
                unrelated.terminate()
                unrelated.wait(timeout=10)
            print(f'Isolation contract evidence: {output}')
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(IsolationContract))
    return 0 if result.wasSuccessful() else 1


# Children wait for a parent gate before spawning anything. On Windows the helper
# joins our Job Object first, so even Vite/esbuild/Chromium descendants are owned.
class IsolatedProcesses:
    def __init__(self, output):
        self.output = Path(output)
        self.children = []
        self.logs = []
        self.job = None
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            class BasicLimits(ctypes.Structure):
                _fields_ = [('process_time', ctypes.c_int64), ('job_time', ctypes.c_int64),
                            ('flags', wintypes.DWORD), ('min_ws', ctypes.c_size_t), ('max_ws', ctypes.c_size_t),
                            ('process_limit', wintypes.DWORD), ('affinity', ctypes.c_size_t),
                            ('priority', wintypes.DWORD), ('scheduling', wintypes.DWORD)]
            class IoCounters(ctypes.Structure):
                _fields_ = [(name, ctypes.c_uint64) for name in ('read_ops', 'write_ops', 'other_ops', 'read_bytes', 'write_bytes', 'other_bytes')]
            class ExtendedLimits(ctypes.Structure):
                _fields_ = [('basic', BasicLimits), ('io', IoCounters), ('process_memory', ctypes.c_size_t),
                            ('job_memory', ctypes.c_size_t), ('peak_process_memory', ctypes.c_size_t), ('peak_job_memory', ctypes.c_size_t)]
            self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            self.kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
            self.kernel.CreateJobObjectW.restype = wintypes.HANDLE
            self.kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
            self.kernel.SetInformationJobObject.restype = wintypes.BOOL
            self.kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
            self.kernel.AssignProcessToJobObject.restype = wintypes.BOOL
            self.kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
            self.kernel.TerminateJobObject.restype = wintypes.BOOL
            self.kernel.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
            self.kernel.QueryInformationJobObject.restype = wintypes.BOOL
            self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            self.kernel.CloseHandle.restype = wintypes.BOOL
            self.job = self.kernel.CreateJobObjectW(None, None)
            if not self.job:
                raise ctypes.WinError(ctypes.get_last_error())
            limits = ExtendedLimits()
            limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not self.kernel.SetInformationJobObject(self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                error = ctypes.WinError(ctypes.get_last_error())
                self.kernel.CloseHandle(self.job)
                self.job = None
                raise error

    def __enter__(self):
        return self

    def start(self, name, command, cwd, env):
        log = (self.output / f'{name}.log').open('wb')
        self.logs.append(log)
        child = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), '--_child', str(cwd), *map(str, command)],
            stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT, env=env,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
            start_new_session=os.name != 'nt',
        )
        self.children.append(child)
        if self.job:
            import ctypes
            if not self.kernel.AssignProcessToJobObject(self.job, int(child._handle)):
                error = ctypes.WinError(ctypes.get_last_error())
                child.terminate()
                child.wait(timeout=10)
                child.stdin.close()
                raise error
        child.stdin.write(b'go\n')
        child.stdin.flush()
        child.stdin.close()
        return child

    def __exit__(self, *_):
        try:
            if self.job:
                import ctypes
                from ctypes import wintypes
                class Accounting(ctypes.Structure):
                    _fields_ = [(name, ctypes.c_int64) for name in ('user', 'kernel', 'period_user', 'period_kernel')] + [(name, wintypes.DWORD) for name in ('faults', 'total', 'active', 'terminated')]
                job, self.job = self.job, None
                try:
                    if not self.kernel.TerminateJobObject(job, 1):
                        raise ctypes.WinError(ctypes.get_last_error())
                    # Termination is asynchronous: wait for all descendants, not
                    # just helper PIDs, before asserting listeners are gone.
                    deadline = time.monotonic() + 15
                    while True:
                        accounting = Accounting()
                        if not self.kernel.QueryInformationJobObject(job, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), None):
                            raise ctypes.WinError(ctypes.get_last_error())
                        self.job_counts = {'totalProcesses': accounting.total, 'activeAfterCleanup': accounting.active}
                        if accounting.active == 0:
                            break
                        if time.monotonic() >= deadline:
                            raise TimeoutError(f'Owned Job Object descendants did not exit: {accounting.active}')
                        time.sleep(0.05)
                finally:
                    self.kernel.CloseHandle(job)
            elif os.name != 'nt':
                import signal
                for child in self.children:
                    try:
                        os.killpg(child.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
            for child in self.children:
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    if os.name != 'nt':
                        os.killpg(child.pid, signal.SIGKILL)
                    else:
                        child.kill()
                    child.wait(timeout=10)
        finally:
            for log in self.logs:
                log.close()


def child_main():
    if sys.stdin.buffer.readline().strip() != b'go':
        return 2
    command = sys.argv[3:]
    process = subprocess.Popen(command, cwd=sys.argv[2], stdin=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    print(f'Owned child pid={process.pid}; command={command!r}', flush=True)
    return process.wait()


def free_ports():
    # Hold both reservations simultaneously so the two ephemeral ports differ.
    with socket.socket() as first, socket.socket() as second:
        first.bind(('127.0.0.1', 0))
        second.bind(('127.0.0.1', 0))
        return first.getsockname()[1], second.getsockname()[1]


def wait_port_closed(port, timeout=10):
    # Winsock listener release can lag behind the job's active-process count.
    deadline, attempts = time.monotonic() + timeout, 0
    while True:
        attempts += 1
        with socket.socket() as probe:
            probe.settimeout(0.5)
            closed = probe.connect_ex(('127.0.0.1', port)) != 0
        if closed or time.monotonic() >= deadline:
            return closed, attempts
        time.sleep(0.1)


def wait_ready(url, process, timeout):
    from urllib.request import ProxyHandler, build_opener
    opener = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f'Service exited ({process.returncode}) before ready: {url}')
        try:
            with opener.open(url, timeout=2) as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        time.sleep(0.2)
    raise TimeoutError(f'Service readiness timeout: {url}')


def main():
    import argparse
    from datetime import datetime, timezone
    import json
    import shutil
    import traceback
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-test', action='store_true', help='Test failure cleanup of a real owned descendant, leaving an unrelated process alive')
    parser.add_argument('--output-dir', type=Path, help='New/empty evidence directory; defaults to a new TEMP/mastery-p21-ui-* directory')
    parser.add_argument('--timeout', type=float, default=300, help='Browser script timeout in seconds')
    parser.add_argument('--qa-script', type=Path, default=Path('docs/qa/p21_docx_ui.py'), help='QA script run against the isolated services')
    parser.add_argument('--startup-timeout', type=float, default=90)
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    root = Path(__file__).resolve().parents[2]
    output = args.output_dir.resolve() if args.output_dir else Path(tempfile.mkdtemp(prefix='mastery-p21-ui-')).resolve()
    if output.exists() and any(output.iterdir()):
        parser.error('Evidence directory must be new or empty; existing files are never overwritten')
    output.mkdir(parents=True, exist_ok=True)
    data = output / 'data'
    data.mkdir()
    api_port, web_port = free_ports()
    api, web = f'http://127.0.0.1:{api_port}', f'http://127.0.0.1:{web_port}'
    env = os.environ.copy()
    env.update({'MASTERY_LAB_DATA_DIR': str(data), 'MASTERY_LAB_DATABASE_URL': f'sqlite:///{(data / "mastery_lab.db").as_posix()}',
                'MASTERY_LAB_HOST': '127.0.0.1', 'MASTERY_LAB_PORT': str(api_port), 'MASTERY_LAB_API_PREFIX': '/api/v1',
                'MASTERY_LAB_CORS_ORIGINS': json.dumps([web]), 'MASTERY_LAB_PROXY_PORT': str(api_port),
                'P21_WEB_URL': web, 'P21_API_URL': api, 'P21_OUTPUT_DIR': str(output),
                'VITE_API_BASE': '/api/v1', 'PYTHONUTF8': '1', 'PYTHONIOENCODING': 'utf-8', 'PYTHONUNBUFFERED': '1', 'NO_COLOR': '1'})
    python = root / ('apps/api/.venv/Scripts/python.exe' if os.name == 'nt' else 'apps/api/.venv/bin/python')
    node = shutil.which('node')
    result = {'startedAt': datetime.now(timezone.utc).isoformat(), 'evidence': str(output), 'api': api, 'web': web,
              'dataDir': str(data), 'databaseUrl': env['MASTERY_LAB_DATABASE_URL'], 'status': 'failed', 'cleanup': {}}
    print(f'P2.1 evidence: {output}', flush=True)
    try:
        if not python.is_file() or not node:
            raise RuntimeError('Existing API venv and Node are required; this runner never installs dependencies')
        with IsolatedProcesses(output) as processes:
            api_process = processes.start('api', [python, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', str(api_port)], root / 'apps/api', env)
            vite_process = processes.start('vite', [node, root / 'apps/web/node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', str(web_port), '--strictPort'], root / 'apps/web', env)
            result['helperPids'] = [api_process.pid, vite_process.pid]
            wait_ready(f'{api}/api/v1/health', api_process, args.startup_timeout)
            wait_ready(web, vite_process, args.startup_timeout)
            wait_ready(f'{web}/api/v1/health', vite_process, args.startup_timeout)
            qa_script = (root / args.qa_script).resolve()
            if root not in qa_script.parents or not qa_script.is_file():
                raise RuntimeError('QA script must exist inside the repository root')
            qa = processes.start('browser', [python, qa_script], root, env)
            result['helperPids'].append(qa.pid)
            result['browserExitCode'] = qa.wait(timeout=args.timeout)
            qa_result = json.loads((output / 'result.json').read_text(encoding='utf-8'))
            result['browserStatus'] = qa_result.get('status')
            if result['browserExitCode'] != 0 or result['browserStatus'] != 'passed':
                raise RuntimeError('Browser contract failed; see browser.log, result.json and failure.png')
            result['status'] = 'passed'
    except Exception as error:
        result['error'] = str(error)
        traceback.print_exc()
    finally:
        if 'processes' in locals():
            result['jobObject'] = getattr(processes, 'job_counts', None)
        for name, port in [('apiPortClosed', api_port), ('vitePortClosed', web_port)]:
            closed, attempts = wait_port_closed(port)
            result['cleanup'][name] = closed
            result.setdefault('portReleaseProbes', {})[name] = attempts
        if not all(result['cleanup'].values()):
            result['status'] = 'failed'
        result['finishedAt'] = datetime.now(timezone.utc).isoformat()
        (output / 'runner-result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['status'] == 'passed' else 1


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(child_main() if sys.argv[1:2] == ['--_child'] else main())
