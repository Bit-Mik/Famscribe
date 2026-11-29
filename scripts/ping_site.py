"""Ping a website every ten minutes while this process is running."""

import argparse
import sys
import time
from datetime import UTC, datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

INTERVAL = 10 * 60


def ping(url):
    request = Request(url, headers={'User-Agent': 'FamScribe-Site-Check/1.0'})
    now = datetime.now(UTC).isoformat(timespec='seconds')
    try:
        with urlopen(request, timeout=90) as response:
            print(f'{now} HTTP {response.status}', flush=True)
            return 200 <= response.status < 300
    except HTTPError as error:
        print(f'{now} HTTP {error.code}', file=sys.stderr, flush=True)
        error.close()
    except (URLError, OSError) as error:
        cause = error.reason if isinstance(error, URLError) else error
        print(f'{now} Request failed ({type(cause).__name__})', file=sys.stderr, flush=True)
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url', help="HTTP(S) URL, such as your site's /health/live/ endpoint")
    parser.add_argument(
        '--once', action='store_true', help='Send one request and return its status'
    )
    args = parser.parse_args()
    try:
        url = urlsplit(args.url)
        valid = url.scheme in ('http', 'https') and url.hostname and url.username is None
    except ValueError:
        valid = False
    if not valid:
        parser.error('Supply an HTTP or HTTPS URL without credentials.')

    try:
        while True:
            started = time.monotonic()
            success = ping(args.url)
            if args.once:
                return 0 if success else 1
            time.sleep(max(0, started + INTERVAL - time.monotonic()))
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    sys.exit(main())
