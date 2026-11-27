"""Hybrid photo search, ported from notebooks/Rag-Pipeline.ipynb.

Vector search + keyword search, fused with Reciprocal Rank Fusion, then reranked by Cohere.
The chat model calls `search_photos` as a tool and writes the answer itself.
"""

from collections import defaultdict
from functools import cache

import cohere
from langchain.tools import tool
import psycopg
from langfuse import get_client

from site_api.config import get_settings
from site_api.llm import registry

settings = get_settings()

CANDIDATES = 30  # results each retriever (vector, keyword) returns
RRF_K = 60  # Reciprocal Rank Fusion smoothing constant; 60 is the standard default
RERANK_MODEL = "rerank-v5.0-pro"
RERANK_TOP_N = 5  # photos kept after reranking
NO_MATCH_THRESHOLD = 0.4  # below this rerank score, a photo isn't relevant enough to show

openai_client = registry.openai_client(settings)
co = cohere.ClientV2(api_key=settings.cohere_api_key)


@cache
def db() -> psycopg.Connection:
    """One shared connection, opened on first use so importing the app doesn't need a database."""
    # .env addresses Postgres by its Docker name (db); from the notebook it's on localhost.
    return psycopg.connect(settings.psycopg_dsn.replace("@db:", "@localhost:"), autocommit=True)


def embed(text: str) -> list[float]:
    """Turn text into a vector with the same model the photos were embedded with."""
    # Recorded by hand rather than with the langfuse.openai client: importing that client patches
    # the OpenAI SDK for the whole process, which would record the chat model's calls twice.
    with get_client().start_as_current_observation(
        as_type="embedding", name="embed-search-query", model=settings.model_embedding, input=text
    ) as observation:
        response = openai_client.embeddings.create(model=settings.model_embedding, input=text)
        observation.update(usage_details={"input": response.usage.prompt_tokens})
    return response.data[0].embedding


def vector_search(query: str, n: int = CANDIDATES) -> list[tuple[int, float]]:
    """The n photos closest in meaning to the query, as [(photo_id, distance)], best first."""
    return (
        db()
        .execute(
            """
        SELECT id, description_embedding <=> %s::vector AS distance
        FROM construction_photos
        ORDER BY distance
        LIMIT %s
        """,
            (embed(query), n),
        )
        .fetchall()
    )


def keyword_search(query: str, n: int = CANDIDATES) -> list[tuple[int, float]]:
    """Photos sharing any query word, ranked by ts_rank_cd, as [(photo_id, score)], best first."""
    return (
        db()
        .execute(
            """
        SELECT id, ts_rank_cd(search_tsv, query.q) AS score
        FROM construction_photos,
             (SELECT replace(plainto_tsquery('english', %s)::text, '&', '|')::tsquery AS q) AS query
        WHERE search_tsv @@ query.q
        ORDER BY score DESC
        LIMIT %s
        """,
            (query, n),
        )
        .fetchall()
    )


def rrf(*ranked_lists: list[tuple[int, float]], k: int = RRF_K) -> list[tuple[int, float]]:
    """Reciprocal Rank Fusion: each list gives every photo in it 1/(k + rank).
    Returns [(photo_id, rrf_score)], best first. The lists' own scores are ignored."""
    scores: dict[int, float] = defaultdict(float)
    for ranked in ranked_lists:
        for rank, (pid, _score) in enumerate(ranked, 1):
            scores[pid] += 1 / (k + rank)
    return sorted(scores.items(), key=lambda item: item[1], reverse=True)


def get_photos(ids: list[int]) -> dict[int, dict]:
    """Look up photos by id, as {photo_id: {"id", "image_file", "description"}}."""
    rows = db().execute(
        "SELECT id, image_file, description FROM construction_photos WHERE id = ANY(%s)", (ids,)
    )
    return {id_: {"id": id_, "image_file": f, "description": d} for id_, f, d in rows}


def rerank(query: str, candidates: list[tuple[int, float]]) -> list[dict]:
    """Re-score candidates with Cohere's reranker, which reads query and description together.
    Returns the top RERANK_TOP_N as photo dicts with a relevance score, best first."""
    ids = [pid for pid, _ in candidates]
    photos = get_photos(ids)

    with get_client().start_as_current_observation(
        name="rerank-photos",
        input={"query": query, "candidate_photo_ids": ids},
        metadata={"model": RERANK_MODEL, "top_n": RERANK_TOP_N},
    ) as observation:
        response = co.rerank(
            model=RERANK_MODEL,
            query=query,
            documents=[photos[pid]["description"] for pid in ids],
            top_n=RERANK_TOP_N,
        )
        ranked = [
            {**photos[ids[r.index]], "relevance": round(r.relevance_score, 3)}
            for r in response.results
        ]
        observation.update(output=[{"id": p["id"], "relevance": p["relevance"]} for p in ranked])
    return ranked

@tool
def search_photos(query: str) -> list[dict]:
    """The tool: up to RERANK_TOP_N photos matching the query, best first.
    Each is {"id", "image_file", "description", "relevance"}. Empty if nothing is relevant."""
    with get_client().start_as_current_observation(
        as_type="retriever", name="search-photo-library", input=query
    ) as observation:
        candidates = rrf(vector_search(query), keyword_search(query))
        photos = [
            photo for photo in rerank(query, candidates) if photo["relevance"] >= NO_MATCH_THRESHOLD
        ]
        observation.update(output=photos)
    return photos
