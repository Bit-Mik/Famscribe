# Famscribe

One account to discover creators, buy content, manage memberships and publish your own work. Built with Django, PostgreSQL, optional Redis caching and a prepaid platform wallet.

## Start here

- [Launch readiness: database, banking, staging and domain](docs/plans/LAUNCH_READINESS_PLAN.md)
- [Development and verification](DOCUMENTATION.md)
- [Code structure and engineering rules](docs/ARCHITECTURE.md)
- [Versioned JSON API](docs/API.md)
- [Authentication and Auth0 setup](docs/setup/AUTHENTICATION.md)
- [Local Docker staging](deploy/README.md)
- [Next development phase](docs/plans/NEXT_PHASE_PLAN.md)
- [Member experience plan](docs/plans/MEMBER_EXPERIENCE_PLAN.md)
- [Content storage and infrastructure plan](docs/plans/SCALABLE_INFRASTRUCTURE_PLAN.md)
- [Cleanup report](docs/progress/CODEBASE_CLEANUP.md)

## Local development

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
npm ci --ignore-scripts
npm run build
.venv/bin/python scripts/dev.py start --port 8088 --exact-port
```

The isolated preview opens at `http://127.0.0.1:8088`. Auth0 is enabled explicitly with `--auth0-config .env`; see the authentication guide. A normal start uses disposable demo provider settings and preserves existing demo data. Keep `.env` and `.local/` private.
