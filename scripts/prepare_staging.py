#!/usr/bin/env python3
"""Generate separate local staging secrets without printing or replacing them."""

import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def prepare():
    directory = ROOT / '.local/staging'
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    output = directory / 'staging.env'
    if output.exists():
        print(f'Existing staging configuration preserved: {output}')
        return
    database_password = secrets.token_hex(32)
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(
            f'SECRET_KEY={secrets.token_hex(64)}\nDB_PASSWORD={database_password}\nPOSTGRES_PASSWORD={database_password}\n'
        )
    print(f'Private staging configuration created: {output}')
    print('See deploy/README.md for the build, migration and startup sequence.')


if __name__ == '__main__':
    prepare()
