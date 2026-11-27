# Construction Site AI Assistant (POC)

A single-user, local POC that turns a site engineer's photos, voice notes and texts into
suggested structured records they approve, and finds photos from plain-English descriptions.

The app runs in Docker. External calls go to the model providers (Anthropic, OpenAI, Cohere) and
to Langfuse Cloud, which holds the agents' prompts and receives a trace of every chat turn
(messages and photo descriptions).

## Quick start

```bash
make setup   # creates .env from .env.example, syncs Python deps
# add your model provider keys and Langfuse Cloud keys to .env
make up      # db, migrate, api, ui
make seed    # copy data/Construction-Photos into the photos volume
```

Photos live in the `photos` Docker volume, not on the host. `make seed` fills it from
`data/Construction-Photos` (not in git) and is safe to repeat. Run it once after the first
`make up`, and again after `make nuke`; until then `/photos/...` returns 404.

| Service  | URL                          |
| -------- | ---------------------------- |
| UI       | http://localhost:8501        |
| API docs | http://localhost:8000/docs   |
| Health   | http://localhost:8000/health |
| Langfuse | https://cloud.langfuse.com   |

Langfuse keys come from your Langfuse Cloud project under Settings > API Keys. The chat needs
them: the agents' prompts live in Langfuse (Prompts in the project sidebar) and are fetched from
there, so a prompt can be edited without a code change. The API uses the version labelled
`production`, and picks up a newly labelled version within about a minute.

Port already taken? Set `API_PORT` or `UI_PORT` in `.env`.

## Everyday commands

```bash
make check                    # fmt check, lint, typecheck, test
make trace-test               # one Claude call + one OpenAI call, traced in Langfuse
make datasets-push            # upload api/evals/datasets/*.json to Langfuse
make migration m="add thing"  # alembic autogenerate into api/migrations/versions
make logs s=api
make seed                     # (re)load photos into the photos volume
make nuke                     # drop all volumes
```

`make help` lists everything.

## Layout

- `api/` FastAPI backend: agent, media, Postgres, every model call, Langfuse reporting.
- `ui/` Streamlit thin client. Talks only to the API over HTTP; shares no code with it.
- `scripts/` helper scripts, including `langfuse_datasets.py` (export and import Langfuse datasets).
- `seed/` demo photos and voice notes.

See the project spec for the full design and milestones. This repo is at **M0: project setup**.
