"""LLM router: Gemini (Gemma 4 26B by default) first, then Groq, then local Ollama.

Cloud providers are skipped when their key is missing or LLM_LOCAL_ONLY=true, so development and
tests use no API quota. Imports are lazy so the API starts without every provider installed.
"""

from langchain_core.language_models import BaseChatModel

from app.config import get_settings

# Seconds a cloud provider gets before the router moves on to the next one. Local Ollama is
# left without a limit because a cold model can legitimately take a while to load.
CLOUD_TIMEOUT = 40

# Output tokens a cloud reply may use. Gemma 4 and gpt-oss spend part of this on hidden reasoning,
# and a week's plan is a few thousand characters of JSON, so the providers' defaults cut it off
# mid-reply (finish_reason "length") and the planner sees unfinished JSON.
MAX_OUTPUT_TOKENS = 8192


def _groq() -> BaseChatModel | None:
    s = get_settings()
    if s.llm_local_only or not s.groq_api_key:
        return None
    from langchain_groq import ChatGroq

    return ChatGroq(
        model=s.groq_model,
        api_key=s.groq_api_key,
        max_retries=1,
        timeout=CLOUD_TIMEOUT,
        max_tokens=MAX_OUTPUT_TOKENS,
    )


def _gemini() -> BaseChatModel | None:
    s = get_settings()
    if s.llm_local_only or not s.gemini_api_key:
        return None
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(
        model=s.gemini_model,
        google_api_key=s.gemini_api_key,
        timeout=CLOUD_TIMEOUT,
        max_retries=1,
        max_output_tokens=MAX_OUTPUT_TOKENS,
    )


def _ollama() -> BaseChatModel:
    s = get_settings()
    from langchain_ollama import ChatOllama

    return ChatOllama(model=s.ollama_model, base_url=s.ollama_base_url)


def get_llm(fast: bool = False) -> BaseChatModel:
    """Return a chat model that falls back down the provider list on errors (e.g. rate limits).

    fast=True tries Groq first: quicker for short jobs a user is waiting on (receipt name
    decoding), where Gemma 4's reasoning adds seconds without helping.

    TODO: add response caching and request batching (proposal: free-tier rate limits).
    """
    cloud = (_groq(), _gemini()) if fast else (_gemini(), _groq())
    primary, *fallbacks = [m for m in cloud if m is not None] + [_ollama()]
    return primary.with_fallbacks(fallbacks) if fallbacks else primary
