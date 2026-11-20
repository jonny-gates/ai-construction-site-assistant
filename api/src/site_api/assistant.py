"""The chat loop: OpenAI's Responses API, with the RAG pipeline as a tool the model can call."""

import json

from site_api.config import get_settings
from site_api.llm import registry
from site_api.rag import search_photos

settings = get_settings()
client = registry.openai_client(settings)

SYSTEM_PROMPT = """You are an assistant for people working on construction projects.
You can chat normally, and you can search the site photo library with the search_photos tool.

When someone asks about photos or what's been seen on site:
- Call search_photos with a short plain-English description of what to look for.
- Answer only from the photo descriptions it returns. Never invent details that aren't described.
- If a photo matches most of the request but not all of it, you can still offer it, but say plainly
  what's different (for example, "this shows red roof tiles going on, but it isn't raining").
- If no photos come back, say you couldn't find any.
- Refer to photos as "photo 157".

Keep answers short and use everyday site language."""

TOOLS = [
    {
        "type": "function",
        "name": "search_photos",
        "description": (
            "Search the site photo library. Returns up to 5 matching photos, best first, each with "
            "an id, a written description of what it shows and a relevance score from 0 to 1. "
            "Returns an empty list if nothing is relevant enough."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "What to look for, e.g. 'orange drainage pipe laid on sand'.",
                }
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        "strict": True,
    }
]


def reply(messages: list[dict]) -> dict:
    """Run one chat turn. messages: [{"role": "user" | "assistant", "content": str}].

    Keeps calling the model until it answers without asking for a tool. Returns the answer and
    every photo the tool found along the way.
    """
    conversation: list = list(messages)
    photos: dict[int, dict] = {}  # keyed by id, so repeat searches don't show a photo twice

    while True:
        response = client.responses.create(
            model=settings.model_chat,
            instructions=SYSTEM_PROMPT,
            input=conversation,
            tools=TOOLS,
        )
        calls = [item for item in response.output if item.type == "function_call"]
        if not calls:
            return {"answer": response.output_text, "photos": list(photos.values())}

        # Give the model back its own output (tool calls, reasoning), then each tool's result.
        conversation += response.output
        for call in calls:
            found = search_photos(**json.loads(call.arguments))
            photos.update({photo["id"]: photo for photo in found})
            conversation.append(
                {
                    "type": "function_call_output",
                    "call_id": call.call_id,
                    "output": json.dumps(found),
                }
            )
