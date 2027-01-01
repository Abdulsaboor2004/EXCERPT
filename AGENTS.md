# EXCERPT

EXCERPT is a Python 3.12 backend for company discovery, professional employment evidence and time-sensitive signals. The CRM, campaigns, billing and UI live elsewhere. Favor small, testable changes that work on a CPU with no API keys. Use PostgreSQL for transactions, MongoDB for US publication and DuckDB for directory snapshots. Set EXCERPT_TEST_POSTGRES to an isolated test database. See [the handoff](docs/next.md) for the current task and [the contract](docs/contract.md) for ingestion semantics.

- Begin with `git status --short`. Preserve unrelated work. Read the relevant files and tests before editing. Work on one acceptance criterion at a time.
- Use synthetic fixtures for tests. Use `.venv/bin/python -m pytest -q --tb=short`, `.venv/bin/ruff check excerpt tests` and `.venv/bin/ruff format --check excerpt tests` from the repository root. If the environment is missing, follow README.md.
- Keep private databases, raw pages, credentials, local planning and person-level evidence out of source control and model prompts. Avoid touching an active benchmark or live databases when developing. Offline tests use temporary databases.
- Public discovery must respect publisher rules, HTTPS and validated hosts, request limits and stop conditions. Preserve suppression, source attribution and provenance. Keep paid services opt-in.
- Distinguish company matches, candidate labels, corroborated employment and unique accepted professionals. Never infer employment from a score alone.
- Update CREDITS.md when adopting sources, libraries or research. Keep upstream licenses intact. EXCERPT uses PolyForm Shield 1.0.0.
- Report files changed, tests actually run and remaining gaps. Update docs/next.md after completing a milestone so a new session can pick up where you stopped.
