# TALENTRA

An AI-powered recruitment and job-seeker platform focused on transparent, explainable hiring.

## Core Features

- Candidate profiles and resume management
- Recruiter and organisation management
- Job creation and application tracking
- AI-assisted resume and job-description matching
- Vacancy-aware candidate ranking
- Explainable shortlisting and rejection decisions
- Candidate feedback and appeals

## Technology Stack

- Frontend: React
- Backend: Python, FastAPI
- Database: PostgreSQL with pgvector
- AI: Ollama and embedding-based matching
- Version Control: Git and GitHub

## Repository Structure

- `frontend/` - Candidate and recruiter interfaces
- `backend/` - API, authentication, database and business logic
- `ai-engine/` - Matching, ranking and explanations
- `database/` - Database migrations
- `docs/` - Architecture and project documentation

## Development

Each team member should work on their assigned feature branch and create pull requests for integration.

### Member 1 Backend Commands

Run from the repository root using `backend\.venv`:

```powershell
# Run backend unit/API tests (isolated SQLite; never touches Neon)
backend\.venv\Scripts\pytest.exe backend/tests -v

# Lint & type-check
backend\.venv\Scripts\ruff.exe check --config backend/pyproject.toml backend/app backend/tests backend/scripts database/migrations/env.py database/migrations/versions
backend\.venv\Scripts\mypy.exe --config-file backend/pyproject.toml backend/app backend/scripts

# Check Alembic migration history offline (run from backend/)
Push-Location backend; .\.venv\Scripts\alembic.exe -c alembic.ini heads; Pop-Location

# Preview RBAC bootstrap (dry-run rolls back)
backend\.venv\Scripts\python.exe backend/scripts/bootstrap_rbac.py sync --dry-run
```

See `docs/proposals/` for architecture, RBAC bootstrap, account lifecycle, organisation access, licensing, shared integration contracts, and migration rollout instructions:
- `docs/proposals/phase5-rbac-bootstrap.md`
- `docs/proposals/phase6-account-lifecycle.md`
- `docs/proposals/phase7-organisation-access.md`
- `docs/proposals/phase8-audit-security-licensing.md`
- `docs/proposals/phase9-integration-contracts.md`
- `docs/proposals/phase10-database-migration-strategy.md`
