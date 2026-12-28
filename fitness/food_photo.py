"""Estimate food and macros from a photo with Claude. Photos are sent to Anthropic, not stored here."""

from __future__ import annotations

import base64
import io
from typing import Literal

import anthropic
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener
from pydantic import BaseModel, Field, ValidationError

from fitness import config

register_heif_opener()  # iPhone photos

MODEL = "claude-opus-5-6"
MAX_SIDE = 1568
PROMPT = """Estimate the nutrition of the food in this photo for a food log.

List each distinct food as its own item, with the edible weight in grams of the portion shown and the \
calories and macros for that whole portion. Judge size from plates, cutlery, hands and packaging. \
Count cooking fat, dressings and sauces that are visible or very likely, as their own items when they \
matter. If a nutrition label is readable, use its numbers. Calories should agree with the macros.

In `assumptions`, say in one or two plain sentences what you guessed that would change the numbers most. \
If there is no food, return no items."""


class FoodItem(BaseModel):
    name: str = Field(description="Short name, including how it was cooked if that is visible")
    grams: float
    kcal: float
    protein: float = Field(description="Grams")
    carbs: float = Field(description="Grams, including fiber")
    fat: float = Field(description="Grams")
    fiber: float = Field(description="Grams")


class Estimate(BaseModel):
    items: list[FoodItem]
    confidence: Literal["low", "medium", "high"]
    assumptions: str


class PhotoError(Exception):
    """A problem to show to the user as is."""


def connected() -> bool:
    return bool(config.secret("ANTHROPIC_API_KEY"))


def prepare(data: bytes) -> str:
    """Shrink and re-encode, which also strips the location a phone saves in its photos."""
    try:
        image = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise PhotoError("That file couldn't be read as a photo.") from exc
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    clean = Image.new("RGB", image.size)
    clean.paste(image)
    out = io.BytesIO()
    clean.save(out, "JPEG", quality=85)
    return base64.standard_b64encode(out.getvalue()).decode()


def estimate(data: bytes, details: str = "") -> Estimate:
    photo = prepare(data)
    prompt = PROMPT
    if details.strip():
        prompt += f"\n\nThe person who ate it says: {details.strip()}\nTrust this over what the photo suggests."
    client = anthropic.Anthropic(api_key=config.secret("ANTHROPIC_API_KEY"), timeout=90, max_retries=1)
    try:
        response = client.beta.messages.parse(
            model=MODEL,
            max_tokens=16000,
            output_config={"effort": "medium"},
            output_format=Estimate,
            # If the model declines a request, another one answers in the same call.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": photo}},
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
        )
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
        raise PhotoError("Anthropic refused the request. Check ANTHROPIC_API_KEY.") from exc
    except anthropic.RateLimitError as exc:
        raise PhotoError("Too many requests right now. Try again in a minute.") from exc
    except anthropic.BadRequestError as exc:
        # Includes running out of credit, which the message explains.
        raise PhotoError(f"Anthropic couldn't process the request: {exc.message}") from exc
    except anthropic.APIStatusError as exc:
        raise PhotoError(f"Anthropic returned an error ({exc.status_code}). Try again shortly.") from exc
    except anthropic.APIConnectionError as exc:
        raise PhotoError("Couldn't reach Anthropic. Check your connection and try again.") from exc
    except (ValidationError, ValueError) as exc:
        raise PhotoError("The estimate came back incomplete. Try again.") from exc
    if response.stop_reason != "end_turn" or response.parsed_output is None:
        raise PhotoError("No estimate came back for that photo. Try another one.")
    result = response.parsed_output
    for item in result.items:
        for field in ("grams", "kcal", "protein", "carbs", "fat", "fiber"):
            setattr(item, field, max(getattr(item, field), 0.0))
    return result
