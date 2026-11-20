# Construction Site AI Assistant (POC)

A single-user, local POC that turns a site engineer's photos, voice notes and texts into
suggested structured records they approve, and finds photos from plain-English descriptions.

Everything runs in Docker. The only external calls are to the Anthropic and OpenAI APIs.

## Quick start

```bash
make setup   # creates .env with generated Langfuse secrets, syncs Python deps
# add ANTHROPIC_API_KEY and OPENAI_API_KEY to .env
make up      # db, migrate, api, ui + the Langfuse stack
```

| Service  | URL                          |
| -------- | ---------------------------- |
| UI       | http://localhost:8501        |
| API docs | http://localhost:8000/docs   |
| Health   | http://localhost:8000/health |
| Langfuse | http://localhost:3000        |

Langfuse sign-in uses `LANGFUSE_INIT_USER_EMAIL` and `LANGFUSE_INIT_USER_PASSWORD` from `.env`.

Low on memory? `make up-lite` starts the app without Langfuse.

Port already taken? Set `API_PORT`, `UI_PORT` or `LANGFUSE_PORT` in `.env`.

## Everyday commands

```bash
make check                    # fmt check, lint, typecheck, test
make trace-test               # one Claude call + one OpenAI call, traced in Langfuse
make migration m="add thing"  # alembic autogenerate into api/migrations/versions
make logs s=api
make nuke                     # drop all volumes
```

`make help` lists everything.

## Layout

- `api/` FastAPI backend: agent, media, Postgres, every model call, Langfuse reporting.
- `ui/` Streamlit thin client. Talks only to the API over HTTP; shares no code with it.
- `scripts/` `init-db.sql` (creates Langfuse's database) and helper scripts.
- `seed/` demo photos and voice notes.

See the project spec for the full design and milestones. This repo is at **M0: project setup**.
