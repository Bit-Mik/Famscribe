#!/usr/bin/env python3
"""Manage one loopback-only development server. Run --help for commands."""

import argparse
import fcntl
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = ROOT / '.local' / 'server'
STATE_FILE = STATE_DIR / 'state.json'
LOG_FILE = STATE_DIR / 'server.log'
DEMO_ROOT = ROOT / '.local' / 'demo'
SCRIPT = Path(__file__).resolve()


def prepare_demo(directory):
    directory = Path(directory).resolve()
    if directory == ROOT:
        raise RuntimeError('The demo directory must be separate from the project root.')
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    marker = directory / '.famscribe-demo'
    if not marker.exists():
        if any(directory.iterdir()):
            raise RuntimeError('Refusing to seed an existing, unmarked directory.')
        marker.write_text('Famscribe isolated demo data\n')
    return directory


def interpreter():
    executable = ROOT / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not executable.is_file():
        raise RuntimeError(
            'Create a native .venv and install requirements.txt first. See DOCUMENTATION.md.'
        )
    return str(executable)


def environment(
    mode, port, directory=None, google_config=None, auth0_config=None, razorpay_test_config=None
):
    env = dict(os.environ)
    env['PYTHONUNBUFFERED'] = '1'
    if mode == 'demo':
        env.update(
            DJANGO_SETTINGS_MODULE='famscribe_project.settings_demo',
            FAMSCRIBE_DEMO_ROOT=str(directory or DEMO_ROOT),
            FAMSCRIBE_DEMO_URL=f'http://127.0.0.1:{port}',
        )
        env['FAMSCRIBE_DEMO_GOOGLE_ENABLED'] = ''
        env['FAMSCRIBE_DEMO_AUTH0_ENABLED'] = ''
        env['FAMSCRIBE_DEMO_RAZORPAY_ENABLED'] = ''
    else:
        env['DJANGO_SETTINGS_MODULE'] = 'famscribe_project.settings'
        # Configuration checks below reject production mode before starting runserver.
    if google_config:
        if mode != 'demo':
            raise RuntimeError(
                '--google-config is for the isolated demo. Project mode uses its configured environment.'
            )
        from dotenv import dotenv_values

        path = Path(google_config)
        if not path.is_file():
            raise RuntimeError('Google configuration file was not found.')
        values = dotenv_values(path)
        for key in ('GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET'):
            if not values.get(key):
                raise RuntimeError(f'Configure {key} in the private Google configuration file.')
            env[key] = values[key]
        # Import only OAuth keys, never payment/storage/database credentials.
        env['FAMSCRIBE_DEMO_GOOGLE_ENABLED'] = '1'
    if auth0_config:
        if mode != 'demo' or google_config:
            raise RuntimeError(
                '--auth0-config is for the isolated demo; choose either Auth0 or direct Google.'
            )
        from dotenv import dotenv_values

        path = Path(auth0_config)
        if not path.is_file():
            raise RuntimeError('Auth0 configuration file was not found.')
        values = dotenv_values(path)
        for key in ('AUTH0_DOMAIN', 'AUTH0_CLIENT_ID', 'AUTH0_CLIENT_SECRET'):
            if not values.get(key):
                raise RuntimeError(f'Configure {key} in the private Auth0 configuration file.')
            env[key] = values[key]
        env['FAMSCRIBE_DEMO_AUTH0_ENABLED'] = '1'
    if razorpay_test_config:
        if mode != 'demo':
            raise RuntimeError('--razorpay-test-config is for the isolated demo only.')
        from dotenv import dotenv_values

        path = Path(razorpay_test_config)
        if not path.is_file():
            raise RuntimeError('Razorpay test configuration file was not found.')
        values = dotenv_values(path)
        for key in ('RAZORPAY_KEY_ID', 'RAZORPAY_KEY_SECRET'):
            if not values.get(key):
                raise RuntimeError(f'Configure {key} in the private Razorpay configuration file.')
            env[key] = values[key]
        if not env['RAZORPAY_KEY_ID'].startswith('rzp_test_'):
            raise RuntimeError('The demo accepts only Razorpay test keys (rzp_test_).')
        env['RAZORPAY_WEBHOOK_SECRET'] = values.get('RAZORPAY_WEBHOOK_SECRET') or ''
        # Never import payout, storage, database or unrelated credentials from this file.
        env['FAMSCRIBE_DEMO_RAZORPAY_ENABLED'] = '1'
    return env


def read_state():
    try:
        value = json.loads(STATE_FILE.read_text())
        return value if isinstance(value, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def owned_process(state):
    """A stale PID never authorizes terminating an unrelated process."""
    try:
        pid = int(state['pid'])
        args = Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')
        expected = str(SCRIPT).encode()
        position = args.index(b'--instance')
        return expected in args and args[position + 1] == str(state['instance']).encode()
    except (OSError, ValueError, KeyError, IndexError):
        return False


def health(url, instance):
    try:
        # Never proxy loopback requests or follow redirects to another service.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None

        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(url + '/health/ready/', timeout=2) as response:
            data = json.load(response)
            ready = (
                response.status == 200
                and data.get('status') == 'ready'
                and response.headers.get('X-Famscribe-Dev-Instance') == instance
            )
        if not ready:
            return False
        # Readiness alone cannot detect an old process with broken lazy imports.
        with opener.open(url + '/creator/auth/sign-in/', timeout=2) as response:
            return response.status == 200
    except (OSError, urllib.error.URLError, ValueError):
        return False


def choose_port(requested, exact=False):
    for port in range(requested, requested + (1 if exact else 20)):
        if not 1024 <= port <= 65535:
            break
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(('127.0.0.1', port))
                return port
            except OSError as error:
                if error.errno in {1, 13}:
                    raise RuntimeError(
                        'This environment does not permit binding localhost. Run the same command in your local terminal or grant execution access.'
                    ) from error
    raise RuntimeError('No free port found; choose another --port.')


@contextmanager
def state_lock():
    STATE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (STATE_DIR / 'lock').open('a') as lock:
        deadline = time.monotonic() + 5
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise RuntimeError('Another development-server operation is in progress.')
                time.sleep(0.1)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def preflight(
    mode, port, directory, google_config=None, auth0_config=None, razorpay_test_config=None
):
    env = environment(mode, port, directory, google_config, auth0_config, razorpay_test_config)
    check = 'from django.conf import settings; assert not settings.IS_PRODUCTION, "Use Gunicorn for production, not the local runner."'
    subprocess.run(
        [interpreter(), str(ROOT / 'manage.py'), 'shell', '-c', check],
        cwd=ROOT,
        env=env,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run([interpreter(), str(ROOT / 'manage.py'), 'check'], cwd=ROOT, env=env, check=True)
    if mode == 'demo':
        subprocess.run(
            [interpreter(), str(ROOT / 'manage.py'), 'migrate', '--noinput'],
            cwd=ROOT,
            env=env,
            check=True,
        )
        subprocess.run(
            [interpreter(), str(ROOT / 'manage.py'), 'seed_demo'], cwd=ROOT, env=env, check=True
        )
    else:
        subprocess.run(
            [interpreter(), str(ROOT / 'manage.py'), 'migrate', '--check'],
            cwd=ROOT,
            env=env,
            check=True,
        )
    if not (ROOT / 'apps/common/static/common/css/tailwind.css').is_file():
        raise RuntimeError(
            'Run npm ci --ignore-scripts and npm run build to prepare frontend assets.'
        )
    return env


def start(args):
    with state_lock():
        state = read_state()
        if owned_process(state):
            print(f'Already running: {state["url"]} ({state["mode"]})')
            if not health(state['url'], state['instance']):
                raise RuntimeError(
                    'Existing server is not ready. Inspect scripts/dev.py logs or stop it before restarting.'
                )
            return
        directory = prepare_demo(args.data_dir or DEMO_ROOT) if args.mode == 'demo' else None
        port = choose_port(args.port, args.exact_port)
        env = preflight(
            args.mode,
            port,
            directory,
            getattr(args, 'google_config', None),
            getattr(args, 'auth0_config', None),
            getattr(args, 'razorpay_test_config', None),
        )
        instance = secrets.token_hex(16)
        env['FAMSCRIBE_DEV_INSTANCE'] = instance
        fd = os.open(LOG_FILE, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, 'ab') as log:
            process = subprocess.Popen(
                [interpreter(), str(SCRIPT), 'serve', '--port', str(port), '--instance', instance],
                cwd=ROOT,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        state = {
            'pid': process.pid,
            'instance': instance,
            'url': f'http://127.0.0.1:{port}',
            'mode': args.mode,
            'data_dir': str(directory) if directory else None,
        }
        temporary = STATE_FILE.with_suffix('.tmp')
        temporary.write_text(json.dumps(state))
        temporary.chmod(0o600)
        temporary.replace(STATE_FILE)
        for _ in range(40):
            if process.poll() is not None:
                STATE_FILE.unlink(missing_ok=True)
                raise RuntimeError(f'Server exited. Inspect {LOG_FILE}.')
            if health(state['url'], instance):
                print(f'Running: {state["url"]} ({args.mode})')
                if directory:
                    print(f'Demo login details: {directory / "credentials.json"}')
                    print(f'Demo sign-in emails: {directory / "emails"}')
                if getattr(args, 'razorpay_test_config', None):
                    print('Razorpay test checkout enabled; no real money is charged.')
                print(f'Log: {LOG_FILE}')
                return
            time.sleep(0.25)
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=5)
        STATE_FILE.unlink(missing_ok=True)
        raise RuntimeError(f'Server did not become ready. Inspect {LOG_FILE}.')


def stop(_args):
    with state_lock():
        state = read_state()
        if not owned_process(state):
            STATE_FILE.unlink(missing_ok=True)
            print('No managed server is running.')
            return
        os.killpg(int(state['pid']), signal.SIGTERM)
        for _ in range(30):
            if not owned_process(state):
                break
            time.sleep(0.1)
        else:
            raise RuntimeError('Server has not stopped yet; inspect the process before retrying.')
        STATE_FILE.unlink(missing_ok=True)
        print('Stopped the managed Famscribe server.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    launch = actions.add_parser('start', help='Start in background; demo data is the default.')
    launch.add_argument('--mode', choices=['demo', 'project'], default='demo')
    launch.add_argument('--port', type=int, default=8080)
    launch.add_argument('--exact-port', action='store_true')
    launch.add_argument('--data-dir', type=Path)
    launch.add_argument(
        '--google-config',
        type=Path,
        help='Opt into real Google OAuth using only OAuth keys from this private file.',
    )
    launch.add_argument(
        '--auth0-config',
        type=Path,
        help='Opt into Auth0 using only its three keys from this private file.',
    )
    launch.add_argument(
        '--razorpay-test-config',
        type=Path,
        help='Enable Razorpay test checkout using only checkout keys from this private file.',
    )
    actions.add_parser('stop', help='Stop only the server created by this runner.')
    actions.add_parser('status', help='Show process and readiness status.')
    actions.add_parser('logs', help='Show the local log file path.')
    serving = actions.add_parser('serve', help=argparse.SUPPRESS)
    serving.add_argument('--port', type=int, required=True)
    serving.add_argument('--instance', required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == 'start':
            start(args)
        elif args.action == 'stop':
            stop(args)
        elif args.action == 'status':
            state = read_state()
            alive = owned_process(state)
            ready = alive and health(state['url'], state['instance'])
            print(
                json.dumps(
                    {
                        'running': alive,
                        'ready': ready,
                        'url': state.get('url') if alive else None,
                        'mode': state.get('mode') if alive else None,
                    }
                )
            )
            return 0 if ready else 1
        elif args.action == 'logs':
            print(LOG_FILE)
        else:
            if os.environ.get('FAMSCRIBE_DEV_INSTANCE') != args.instance:
                raise RuntimeError('Serve must be launched by the managed runner.')
            os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'famscribe_project.settings_demo')
            sys.path.insert(0, str(ROOT))
            import django

            django.setup()
            from django.core.management import call_command

            with subprocess.Popen(
                [interpreter(), str(ROOT / 'manage.py'), 'process_post_videos', '--watch'], cwd=ROOT
            ) as worker:
                try:
                    call_command('runserver', f'127.0.0.1:{args.port}', use_reloader=False)
                finally:
                    worker.terminate()
    except (RuntimeError, subprocess.CalledProcessError, OSError) as error:
        print(f'Error: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
