"""Run Gunicorn and the video worker in the same container."""

import os
import signal
import subprocess
import sys
import time
from contextlib import suppress


def main():
    stopping = False
    processes = []

    def stop(_signal, _frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        for command in (
            [sys.executable, 'manage.py', 'process_post_videos', '--watch'],
            [
                'gunicorn',
                'famscribe_project.wsgi:application',
                '--bind',
                '0.0.0.0:8080',
                '--timeout',
                '90',
                *sys.argv[1:],
            ],
        ):
            processes.append(subprocess.Popen(command, start_new_session=True))
        while not stopping:
            for process in processes:
                if process.poll() is not None:
                    return process.returncode if process.returncode > 0 else 1
            time.sleep(0.25)
        return 0
    finally:
        for process in processes:
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGTERM)
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                with suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait()


if __name__ == '__main__':
    raise SystemExit(main())
