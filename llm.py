"""Free-model backend: OpenRouter free models first, local Ollama as fallback.

Both speak the OpenAI chat API, so one client class covers them.
"""
import logging

from openai import AsyncOpenAI

log = logging.getLogger(__name__)


class LLM:
    def __init__(self, openrouter_key: str, openrouter_models: list[str],
                 ollama_base_url: str, ollama_model: str):
        self.backends: list[tuple[str, AsyncOpenAI, str]] = []
        if openrouter_key:
            client = AsyncOpenAI(
                api_key=openrouter_key,
                base_url="https://openrouter.ai/api/v1",
                default_headers={"X-Title": "personal-telegram-bot"},
                timeout=60,
            )
            for m in openrouter_models:
                self.backends.append(("openrouter", client, m))
        if ollama_model:
            client = AsyncOpenAI(api_key="ollama", base_url=ollama_base_url, timeout=120)
            self.backends.append(("ollama", client, ollama_model))
        if not self.backends:
            raise ValueError("Set OPENROUTER_API_KEY or OLLAMA_MODEL, or both.")
        self.last_used = None

    async def chat(self, messages: list[dict], max_tokens: int = 800) -> str:
        errors = []
        for name, client, model in self.backends:
            try:
                resp = await client.chat.completions.create(
                    model=model, messages=messages, max_tokens=max_tokens, temperature=0.4,
                )
                text = (resp.choices[0].message.content or "").strip()
                if not text:
                    raise RuntimeError("empty answer")
                self.last_used = f"{name}:{getattr(resp, 'model', None) or model}"
                return text
            except Exception as e:  # rate limit, network, model gone: try the next one
                log.warning("backend %s/%s failed: %s", name, model, e)
                errors.append(f"{name}/{model}: {type(e).__name__}")
        raise RuntimeError("All model backends failed: " + "; ".join(errors))
