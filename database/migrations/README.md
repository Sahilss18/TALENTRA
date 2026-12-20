# Talentra Alembic Migrations — Safe Baseline Strategy

No database-changing revisions exist yet. Do **not** run `alembic stamp` or `alembic upgrade` against Neon until:

1. Credentials are configured locally in `backend/.env` (never committed).
2. Read-only inspection completes:
   ```powershell
   cd backend
   python scripts/inspect_neon_schema.py
   ```
3. Any drift between live Neon and `docs/reference/talentra-001_initial_schema.sql` is reviewed and approved.
4. Phase 2 SQLAlchemy models are registered in `app/models/__init__.py`.
5. An empty baseline revision `0001_baseline_existing_schema` is reviewed, stamped on Neon (`alembic stamp 0001_baseline_existing_schema`), and verified with a read-only autogenerate dry-run showing zero destructive operations.

## Rules
- Always use `DIRECT_DATABASE_URL` (unpooled Neon endpoint) for Alembic.
- Never call `Base.metadata.create_all()` in application code.
- Never auto-run migrations during app startup.
- Keep `upgrade()` and `downgrade()` small, reversible, and tested on a local PG or Neon branch first.
