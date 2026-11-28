"""Adding an uploaded photo to the photo library.

The seed photos were described and embedded once, in the notebooks. This does the same for one
photo at a time: save the file, have the vision model describe it, embed the description and
insert the row. After that rag.search_photos finds it like any other photo.
"""

import base64
import io
import uuid
from functools import cache
from typing import Any

import pillow_heif
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langfuse import get_client, propagate_attributes
from PIL import Image, ImageOps, UnidentifiedImageError

from site_api import rag
from site_api.config import get_settings
from site_api.llm import registry, tracing

settings = get_settings()

UPLOADS_FOLDER = "uploads"  # inside photos_dir, next to the seed photos' category folders
MAX_SIDE = 2048  # pixels; phone photos are far bigger than the model or the gallery needs

pillow_heif.register_heif_opener()  # lets Pillow open the HEIC photos iPhones take


class NotAPhotoError(ValueError):
    """The uploaded file isn't an image Pillow can open."""


@cache
def vision() -> ChatOpenAI:
    """Created on first use, so importing the app doesn't need a model key."""
    return registry.vision_model(settings)


def to_jpeg(data: bytes) -> bytes:
    """Any image the user uploads, as an upright JPEG no bigger than MAX_SIDE on its long side."""
    try:
        # Phones store a sideways photo plus a "rotate me" tag; apply it before the tag is lost.
        image = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        raise NotAPhotoError("Only photos can be attached.") from exc
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()


def describe(jpeg: bytes) -> str:
    """What the photo shows, in the same style as the seed photos' descriptions so that search
    ranks old and new photos alike."""
    prompt = get_client().get_prompt("photo-description", label="production")
    image = {"type": "image", "base64": base64.b64encode(jpeg).decode(), "mime_type": "image/jpeg"}
    with propagate_attributes(prompt=prompt):
        response = vision().invoke(
            [SystemMessage(prompt.compile()), HumanMessage([image])],
            {"callbacks": [tracing.langchain_handler()]},
        )
    return response.text.strip()


def add_photo(jpeg: bytes) -> dict[str, Any]:
    """Add one photo (as to_jpeg returns it) to the library.
    Returns it as {"id", "image_file", "description"}."""
    image_file = f"{UPLOADS_FOLDER}/{uuid.uuid4().hex}.jpg"
    with get_client().start_as_current_observation(
        name="add-photo-to-library", input=image_file
    ) as observation:
        description = describe(jpeg)
        embedding = rag.embed(description, name="embed-photo-description")

        # The file goes in the photos volume, so the /photos route serves it like a seed photo.
        path = settings.photos_dir / image_file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(jpeg)

        row = (
            rag.db()
            .execute(
                """
            INSERT INTO construction_photos
                (date_taken, image_file, description, description_embedding)
            VALUES (now(), %s, %s, %s::vector)
            RETURNING id
            """,
                (image_file, description, embedding),
            )
            .fetchone()
        )
        assert row is not None  # INSERT ... RETURNING always gives the new row back
        photo = {"id": row[0], "image_file": image_file, "description": description}
        observation.update(output=photo)
    return photo
