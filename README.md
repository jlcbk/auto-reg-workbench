# Homologation Intelligence Platform

Automotive homologation regulation compiler, SQLite/FTS5 knowledge base, and same-type (`附3`) web workbench.

## Layout
- `engine/`: compilers, PDF/OCR postprocessors, `domain_types.py`, SQLite store (`db.py`), web API (`api_server.py`)
- `skills/std-pdf-to-markdown/scripts/`: standalone PDF-to-Markdown CLI scripts
- `tools/repo_lint.py`, `tests/`, `scripts/ci_check.py`: static/contract checks and regression suite
- `web/index.html`: frontend workbench

## Run
```bash
.venv/bin/python scripts/ci_check.py
.venv/bin/python engine/db.py status
.venv/bin/python engine/api_server.py
```
