"""Rehearse on a SQLite backup; never modify the source database."""

import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parent.parent
source = Path(os.environ.get('SQLITE_PATH', root / 'db.sqlite3'))
with tempfile.TemporaryDirectory(prefix='famscribe-migration-') as directory:
    target = Path(directory) / 'rehearsal.sqlite3'
    with (
        sqlite3.connect(f'file:{source}?mode=ro', uri=True) as before,
        sqlite3.connect(target) as copied,
    ):
        before.backup(copied)
        tables = [
            row[0]
            for row in before.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE 'accounts_%' OR name LIKE 'products_%' OR name LIKE 'content_%' OR name LIKE 'payments_%' OR name LIKE 'chat_%' OR name LIKE 'analytics_%' OR name='auth_user')"
            )
        ]
        snapshot = {
            name: before.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0] for name in tables
        }
        money = before.execute(
            'SELECT id, reference_id, total_amount_paid, platform_fee_taken, creator_earnings FROM payments_transaction ORDER BY id'
        ).fetchall()
    # A hosted DATABASE_URL must never take precedence over the SQLite snapshot.
    env = dict(
        os.environ,
        DJANGO_SETTINGS_MODULE='famscribe_project.settings',
        APP_ENV='development',
        LOAD_DOTENV='False',
        DATABASE_URL='',
        DB_ENGINE='',
        SQLITE_PATH=str(target),
        USE_CLOUD_STORAGE='False',
    )
    subprocess.run(
        [sys.executable, 'manage.py', 'migrate', '--noinput'], cwd=root, env=env, check=True
    )
    with sqlite3.connect(target) as after:
        for name, count in snapshot.items():
            current = after.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
            assert current == count, (
                f'{name}: changed record count {count} -> {current}; investigate before migration.'
            )
        assert (
            money
            == after.execute(
                'SELECT id, reference_id, total_amount_paid, platform_fee_taken, creator_earnings FROM payments_transaction ORDER BY id'
            ).fetchall()
        ), 'Financial amounts changed.'
        assert not after.execute('PRAGMA foreign_key_check').fetchall(), 'Broken foreign keys.'
        assert after.execute('PRAGMA integrity_check').fetchone()[0] == 'ok', (
            'Integrity check failed.'
        )
    print(
        f'Rehearsal passed: all {len(tables)} existing business/user tables retained their records; financial amounts and references preserved.'
    )
