"""The provider-neutral interface every LLM client implements."""

from collections.abc import AsyncIterator
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T", bound=BaseModel)

Intent = Literal["smalltalk", "research", "hypothesis", "data"]


class LLMError(Exception):
    pass


class LLMRateLimited(LLMError):
    """The provider refused for quota/rate reasons (HTTP 429)."""


class LLMUnavailable(LLMError):
    """Any other provider failure (network, 5xx, malformed output)."""


class Plan(BaseModel):
    intent: Intent
    corrected_query: str = Field(description="The question with typos fixed, same language.")
    pubmed_query: str = Field(description="PubMed boolean query in English.")
    trials_query: str = Field(description="Plain keywords for ClinicalTrials.gov in English.")
    compounds: list[str] = Field(default_factory=list)
    targets: list[str] = Field(default_factory=list, description="Genes or proteins.")
    diseases: list[str] = Field(default_factory=list)


class Hypothesis(BaseModel):
    title: str
    rationale: str
    citations: list[int] = Field(default_factory=list)
    confidence: Literal["low", "medium", "high"]
    confidence_reason: str
    experiment: str


class HypothesisSet(BaseModel):
    hypotheses: list[Hypothesis]


class Title(BaseModel):
    title: str


class LLMClient(Protocol):
    async def generate_json(
        self, system: str, prompt: str, schema: type[T], *, fast: bool = True
    ) -> T: ...

    def stream_text(
        self, system: str, prompt: str, *, fast: bool = False
    ) -> AsyncIterator[str]: ...

    async def embed(
        self, texts: list[str], *, kind: Literal["query", "document"]
    ) -> list[list[float]]: ...

    async def describe_image(self, data: bytes, mime: str, prompt: str) -> str: ...
