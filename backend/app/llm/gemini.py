"""Google Gemini client (google-genai SDK)."""

import asyncio
import math
from collections.abc import AsyncIterator
from typing import Literal, TypeVar

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from ..config import Settings
from .base import LLMRateLimited, LLMUnavailable

T = TypeVar("T", bound=BaseModel)

EMBED_BATCH = 100


def _normalize(values: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in values)) or 1.0
    return [v / norm for v in values]


TRANSIENT = {429, 500, 503, 504}


def _transient(exc: Exception) -> bool:
    if isinstance(exc, errors.APIError):
        return exc.code in TRANSIENT
    return "timeout" in type(exc).__name__.lower() or "timeout" in str(exc).lower()


def _translate(exc: Exception) -> Exception:
    if isinstance(exc, errors.APIError) and exc.code == 429:
        return LLMRateLimited(str(exc))
    return LLMUnavailable(f"{type(exc).__name__}: {exc}")


class GeminiLLM:
    def __init__(self, settings: Settings):
        # Fail fast: the pipeline has its own fallback (fast model on 429) and must not sit
        # in hidden SDK retries while the user watches a spinner.
        self.client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(
                timeout=60_000, retry_options=types.HttpRetryOptions(attempts=1)
            ),
        )
        self.model = settings.llm_model
        self.fast_model = settings.llm_fast_model
        self.embed_model = settings.embed_model
        self.dim = settings.embed_dim
        self.thinking_level = settings.llm_thinking_level

    def _config(self, system: str, **kw) -> types.GenerateContentConfig:
        if self.thinking_level:
            kw["thinking_config"] = types.ThinkingConfig(thinking_level=self.thinking_level)
        return types.GenerateContentConfig(system_instruction=system, **kw)

    async def generate_json(
        self, system: str, prompt: str, schema: type[T], *, fast: bool = True
    ) -> T:
        # The free tier's models are sometimes "experiencing high demand" (503) or rate
        # limited (429); try the other Flash model once before giving up.
        models = [self.fast_model, self.model] if fast else [self.model, self.fast_model]
        resp = None
        for i, model in enumerate(models):
            try:
                resp = await self.client.aio.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=self._config(
                        system,
                        response_mime_type="application/json",
                        response_schema=schema,
                        temperature=0.2,
                    ),
                )
                break
            except Exception as exc:
                if i == 0 and _transient(exc):
                    continue
                raise _translate(exc) from exc
        if resp is not None and isinstance(resp.parsed, schema):
            return resp.parsed
        try:
            return schema.model_validate_json((resp.text if resp else "") or "")
        except ValidationError as exc:
            raise LLMUnavailable("Model returned malformed JSON") from exc

    async def stream_text(
        self, system: str, prompt: str, *, fast: bool = False
    ) -> AsyncIterator[str]:
        try:
            stream = await self.client.aio.models.generate_content_stream(
                model=self.fast_model if fast else self.model,
                contents=prompt,
                config=self._config(system, temperature=0.3),
            )
            async for chunk in stream:
                if chunk.text:
                    yield chunk.text
        except (LLMRateLimited, LLMUnavailable):
            raise
        except Exception as exc:
            raise _translate(exc) from exc

    async def embed(
        self, texts: list[str], *, kind: Literal["query", "document"]
    ) -> list[list[float]]:
        task = "RETRIEVAL_QUERY" if kind == "query" else "RETRIEVAL_DOCUMENT"
        out: list[list[float]] = []
        for i in range(0, len(texts), EMBED_BATCH):
            batch = texts[i : i + EMBED_BATCH]
            resp = None
            for attempt in range(2):
                try:
                    resp = await self.client.aio.models.embed_content(
                        model=self.embed_model,
                        contents=batch,
                        config=types.EmbedContentConfig(
                            task_type=task, output_dimensionality=self.dim
                        ),
                    )
                    break
                except Exception as exc:
                    if attempt == 0 and _transient(exc):
                        await asyncio.sleep(0.6)
                        continue
                    raise _translate(exc) from exc
            if not resp.embeddings or len(resp.embeddings) != len(batch):
                raise LLMUnavailable("Embedding response size mismatch")
            out.extend(_normalize(list(e.values or [])) for e in resp.embeddings)
        return out

    async def describe_image(self, data: bytes, mime: str, prompt: str) -> str:
        try:
            resp = await self.client.aio.models.generate_content(
                model=self.model,
                contents=[types.Part.from_bytes(data=data, mime_type=mime), prompt],
                config=self._config(
                    "You describe scientific figures and images accurately and concisely.",
                    temperature=0.2,
                ),
            )
        except Exception as exc:
            raise _translate(exc) from exc
        return resp.text or ""

    async def list_models(self) -> list[tuple[str, list[str]]]:
        found = []
        async for m in await self.client.aio.models.list():
            found.append((m.name or "", list(m.supported_actions or [])))
        return found
