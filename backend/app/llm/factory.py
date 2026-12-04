from ..config import Settings
from .base import LLMClient
from .fake import FakeLLM


def make_llm(settings: Settings) -> LLMClient:
    if settings.llm_provider == "gemini":
        from .gemini import GeminiLLM

        if not settings.gemini_api_key:
            raise RuntimeError("LLM_PROVIDER=gemini needs GEMINI_API_KEY")
        return GeminiLLM(settings)
    return FakeLLM(dim=settings.embed_dim)
