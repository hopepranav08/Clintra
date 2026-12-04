"""Pydantic schemas shared across services and the API."""

from typing import Literal

from pydantic import BaseModel, Field

SourceKind = Literal["paper", "trial", "file", "compound", "protein"]


class SourceRef(BaseModel):
    """One numbered piece of evidence shown to the model and to the user.

    `n` is the citation number used in answers (`[n]`).
    """

    n: int
    kind: SourceKind
    id: str
    title: str
    url: str | None = None
    year: int | None = None
    venue: str | None = None  # journal for papers, recruitment status for trials
    snippet: str = Field(default="", max_length=2000)
    authors: list[str] = Field(default_factory=list)
    # Longer text given to the model only; never serialized to clients or storage.
    context: str | None = Field(default=None, exclude=True)
