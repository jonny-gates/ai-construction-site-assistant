from __future__ import annotations

from fastapi import APIRouter, HTTPException, UploadFile, status

from site_api import photos
from site_api.schemas.chats import Photo

router = APIRouter(prefix="/photos", tags=["photos"])


# A plain `def`, not `async def`: describing and embedding a photo are blocking calls, and
# FastAPI runs plain functions in a worker thread so they don't hold up other requests.
@router.post("", response_model=list[Photo], status_code=status.HTTP_201_CREATED)
def upload_photos(files: list[UploadFile]) -> list[Photo]:
    """Add photos to the library. The ids that come back can be sent with a chat message, or
    set as a record's photo_ids."""
    try:
        # Every file is checked before any is added, so one bad file doesn't leave the rest
        # half uploaded.
        jpegs = [photos.to_jpeg(file.file.read()) for file in files]
    except photos.NotAPhotoError as exc:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=str(exc)
        ) from exc
    return [Photo.model_validate(photos.add_photo(jpeg)) for jpeg in jpegs]
