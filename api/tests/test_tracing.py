from site_api.config import Settings
from site_api.llm.tracing import chat_turn


def test_chat_turn_runs_untraced_without_langfuse_keys() -> None:
    settings = Settings(_env_file=None, langfuse_public_key="", langfuse_secret_key="")
    with chat_turn(settings, "chat-1", "hello") as turn:
        assert turn.callbacks == []
        turn.set_output("hi")  # nothing to record, and it must not raise
