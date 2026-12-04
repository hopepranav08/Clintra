"""Deterministic offline LLM for tests, local development and keyless demos.

It is not "smart"; it is predictable. Embeddings are a hashed bag of words (texts that
share words are closer), plans come from simple rules, and answers cite the sources they
are given. Tests can script the next output or make the next call fail.
"""

import asyncio
import hashlib
import math
import re
from collections.abc import AsyncIterator
from typing import Any, Literal, TypeVar

from pydantic import BaseModel

from .base import Hypothesis, HypothesisSet, LLMRateLimited, LLMUnavailable, Plan, Title

T = TypeVar("T", bound=BaseModel)

_WORD = re.compile(r"\w+", re.UNICODE)
_SMALLTALK = re.compile(
    r"^\s*(hi|hello|hey|thanks|thank you|good (morning|evening|afternoon)|who are you|"
    r"what can you do)\b",
    re.IGNORECASE,
)
_STOP = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "of",
    "in",
    "on",
    "for",
    "to",
    "is",
    "are",
    "with",
    "what",
    "how",
    "does",
    "do",
    "about",
    "between",
}


class FakeLLM:
    def __init__(self, dim: int = 768):
        self.dim = dim
        self.next_text: str | None = None
        # Scripted structured output by schema name, e.g. json_script["HypothesisSet"] = {...}
        self.json_script: dict[str, dict[str, Any]] = {}
        self.fail_next: Literal["rate_limit", "unavailable"] | None = None
        # Per-method failure queues, e.g. fail_queue["stream"] = ["rate_limit"].
        self.fail_queue: dict[str, list[str]] = {"json": [], "stream": [], "embed": [], "image": []}
        self.calls: list[tuple[str, bool]] = []
        self.embedded_texts = 0

    def _maybe_fail(self, method: str) -> None:
        kind, self.fail_next = self.fail_next, None
        if kind is None and self.fail_queue.get(method):
            kind = self.fail_queue[method].pop(0)
        if kind == "rate_limit":
            raise LLMRateLimited("fake rate limit")
        if kind == "unavailable":
            raise LLMUnavailable("fake outage")

    # --- embeddings ----------------------------------------------------------------

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for word in _WORD.findall(text.lower()):
            if word in _STOP:
                continue
            h = int.from_bytes(hashlib.sha256(word.encode()).digest()[:8], "big")
            vec[h % self.dim] += 1.0
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0:
            vec[0] = 1.0
            return vec
        return [v / norm for v in vec]

    async def embed(
        self, texts: list[str], *, kind: Literal["query", "document"]
    ) -> list[list[float]]:
        self.calls.append(("embed", False))
        self._maybe_fail("embed")
        self.embedded_texts += len(texts)
        return [self._vector(t) for t in texts]

    # --- structured output ----------------------------------------------------------

    @staticmethod
    def _field(prompt: str, name: str) -> str:
        m = re.search(rf"{name}:\s*\n?(.*?)(?:\n\n[A-Z ]+:|\Z)", prompt, re.DOTALL)
        return m.group(1).strip() if m else ""

    def _plan(self, prompt: str) -> Plan:
        question = self._field(prompt, "QUESTION")
        mode = self._field(prompt, "MODE").split()[0] if self._field(prompt, "MODE") else "research"
        intent = "smalltalk" if _SMALLTALK.match(question) else mode
        words = [w for w in _WORD.findall(question.lower()) if w not in _STOP]
        return Plan(
            intent=intent,
            corrected_query=question,
            pubmed_query=" AND ".join(words[:4]) or question,
            trials_query=" ".join(words[:4]) or question,
            compounds=[w for w in words if w in {"aspirin", "metformin", "caffeine", "imatinib"}],
            targets=[w.upper() for w in words if w in {"egfr", "brca1", "tp53", "kras"}],
        )

    def _hypotheses(self, prompt: str) -> HypothesisSet:
        ns = [int(n) for n in re.findall(r'<source n="(\d+)"', prompt)] or [1]
        return HypothesisSet(
            hypotheses=[
                Hypothesis(
                    title=f"Hypothesis {i + 1} about the question",
                    rationale=f"Motivated by finding [{ns[i % len(ns)]}].",
                    citations=[ns[i % len(ns)]],
                    confidence=["low", "medium", "high"][i % 3],
                    confidence_reason="Based on the strength of the cited evidence.",
                    experiment="A cohort study comparing exposed and unexposed groups.",
                )
                for i in range(3)
            ]
        )

    async def generate_json(
        self, system: str, prompt: str, schema: type[T], *, fast: bool = True
    ) -> T:
        self.calls.append(("json", fast))
        self._maybe_fail("json")
        await asyncio.sleep(0)
        if schema.__name__ in self.json_script:
            return schema.model_validate(self.json_script.pop(schema.__name__))
        if schema is Plan:
            return self._plan(prompt)  # type: ignore[return-value]
        if schema is HypothesisSet:
            return self._hypotheses(prompt)  # type: ignore[return-value]
        if schema is Title:
            question = self._field(prompt, "QUESTION") or prompt
            return Title(title=" ".join(question.split()[:5])[:60] or "New chat")  # type: ignore[return-value]
        raise LLMUnavailable(f"FakeLLM cannot produce {schema.__name__}")

    # --- streaming text -------------------------------------------------------------

    def _answer(self, prompt: str) -> str:
        ns = [int(n) for n in re.findall(r'<source n="(\d+)"', prompt)]
        if not ns:
            return (
                "No sources were retrieved for this question, so I can't give an "
                "evidence-based answer. Try rephrasing it or broadening the topic."
            )
        cites = "".join(f"[{n}]" for n in ns[:2])
        return (
            f"Based on the retrieved evidence, the sources address this question {cites}.\n\n"
            f"- The first source reports a relevant finding [{ns[0]}].\n"
            + (f"- Another source adds context [{ns[1]}].\n" if len(ns) > 1 else "")
            + f"\n**Evidence strength:** {len(ns)} retrieved sources; this is a generated "
            "summary from the offline demo model."
        )

    async def stream_text(
        self, system: str, prompt: str, *, fast: bool = False
    ) -> AsyncIterator[str]:
        self.calls.append(("stream", fast))
        self._maybe_fail("stream")
        if self.next_text is not None:
            text, self.next_text = self.next_text, None
        elif "QUESTION" not in prompt and "SOURCES" not in prompt:
            text = "Hi! I'm Clintra. Ask me a biomedical research question."
        else:
            text = self._answer(prompt)
        for piece in re.findall(r"\S+\s*|\s+", text):
            await asyncio.sleep(0)
            yield piece

    async def describe_image(self, data: bytes, mime: str, prompt: str) -> str:
        self.calls.append(("image", False))
        self._maybe_fail("image")
        return f"An uploaded image ({mime}, {len(data)} bytes). Offline demo description."
