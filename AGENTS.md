# AGENTS.md

Guidance for AI coding agents working in this repository. Humans should start with the [README](README.md).

## Project

Clearance is an IT help desk assistant for a made-up company. The design, and the reasoning behind it, is in [docs/design.md](docs/design.md). Read it before changing behaviour.

## Layout

- `company/`: the made-up company. `people.toml` (people, their groups and current access), `entitlements.toml` (what can be requested, by whom, approved by whom), `documents/` (policies with TOML front matter; `audience` lists the groups that can read each one).
- `backend/src/clearance/`:
  - `models.py`: the database schema.
  - `company.py`: loads and checks `company/`. `db.py`: engine, sessions, reset.
  - `search.py`: full-text search, filtered by the person's groups in SQL.
  - `actions.py`: pending actions and the rules for proposing, deciding and running them.
  - `tools.py`: the tools Claude can call. `prompts.py`: what Claude is told.
  - `model.py`: the boundary with the Claude API. `agent.py`: the tool loop.
  - `api.py`: HTTP routes and streaming. `transcript.py`: stored history to chat messages.
- `backend/tests/`: pytest against Postgres; `fakes.py` scripts the model.
- `backend/evals/`: eval cases and the runner. They call the real API and cost money.
- `frontend/src/`: React and TypeScript. `api.ts` and `types.ts` mirror the API.

## Commands

```sh
docker compose up -d db
cd backend && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest --cov
cd frontend && npm run check && npm run build
```

CI runs the same commands, plus a Docker build ([.github/workflows/ci.yml](.github/workflows/ci.yml)). Keep its actions pinned to a commit.

## Rules that must hold

- **The model never sees what the person cannot read.** Every query over documents filters by the person's groups in SQL. Never add a path that passes unfiltered text to the model, the API or logs.
- **The model never changes anything.** Tools that write only create a pending `Action`. Only `actions.decide`, called by a person through the API, runs one.
- **Identity comes from the server.** No tool takes a person's id or groups as input for permission decisions; tools act as `Context.person`.
- **Restricted documents look missing.** Return 404, never 403, and no message that hints at their existence.
- **The cached prefix is stable.** Tools and the first system block must be identical for every person and request. A test checks this.

## Conventions

- Python 3.13, typed throughout, mypy strict. TypeScript strict, Biome for lint and format.
- Every behaviour change comes with a test. Test permission rules against Postgres, not mocks.
- Keep functions small and files focused. Comments explain why, not what.
- Write plain hyphens, not em dashes, in code, comments and docs.
- Company data is invented. Never add anything based on a real company.
- When a change alters the design, update [docs/design.md](docs/design.md) in the same change.
