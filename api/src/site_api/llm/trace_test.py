"""M0 smoke test: one call to Claude and one to OpenAI, both traced in Langfuse.

Run inside the api container:  make trace-test
"""

from __future__ import annotations

import sys

from langchain_core.messages import HumanMessage
from langfuse import get_client, observe, propagate_attributes

from site_api.config import Settings, get_settings
from site_api.llm.registry import fast_model, openai_client
from site_api.llm.tracing import init_langfuse, langchain_handler


def call_claude(settings: Settings) -> str:
    """Traced by the LangChain callback handler, as graph calls will be."""
    model = fast_model(settings, max_tokens=64)
    reply = model.invoke(
        [HumanMessage(content="Reply with exactly: Site assistant online.")],
        config={"callbacks": [langchain_handler()]},
    )
    return str(reply.content)


@observe(name="openai-embedding", as_type="embedding")
def call_openai(settings: Settings) -> int:
    """Direct SDK call wrapped with @observe, as transcription and embeddings will be."""
    response = openai_client(settings).embeddings.create(
        model=settings.model_embedding, input="rebar cage ready for concrete pour"
    )
    return len(response.data[0].embedding)


@observe(name="m0-trace-test")
def run(settings: Settings) -> tuple[str, int]:
    with propagate_attributes(tags=["m0", "smoke-test"]):
        return call_claude(settings), call_openai(settings)


def main() -> int:
    settings = get_settings()
    langfuse = init_langfuse(settings)
    if langfuse is None:
        print("LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY are not set.", file=sys.stderr)
        return 1
    if not langfuse.auth_check():
        print(f"Langfuse auth failed against {settings.langfuse_host}.", file=sys.stderr)
        return 1
    missing = [
        name
        for name, value in (
            ("ANTHROPIC_API_KEY", settings.anthropic_api_key),
            ("OPENAI_API_KEY", settings.openai_api_key),
        )
        if not value
    ]
    if missing:
        print(f"Set {', '.join(missing)} in .env first.", file=sys.stderr)
        return 1

    try:
        reply, dim = run(settings)
    finally:
        get_client().flush()

    print(f"Claude ({settings.model_fast}): {reply.strip()}")
    print(f"OpenAI ({settings.model_embedding}): {dim}-d embedding")
    print(f"Check the traces at {settings.langfuse_host.replace('langfuse-web', 'localhost')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
