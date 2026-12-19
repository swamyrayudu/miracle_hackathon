"""Thin client for any OpenAI-compatible chat endpoint serving open-source models
(Groq, OpenRouter, Together, Hugging Face router, Ollama, vLLM ...).

Every call asks for a JSON object, validates it against a Pydantic schema and raises LLMError
on failure so callers can fall back to the deterministic heuristics."""
import base64
import json
import logging
import re
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from ..config import get_settings

log = logging.getLogger(__name__)
settings = get_settings()
T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


_client = None


def _get_client():
    global _client
    if _client is None:
        from openai import OpenAI

        _client = OpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key or "not-needed",  # local servers such as Ollama ignore the key
            timeout=settings.llm_timeout_seconds,
            max_retries=1,
        )
    return _client


def _extract_json(text: str) -> str:
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fenced:
        return fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        return text[start : end + 1]
    return text


def chat_json(
    schema: type[T],
    system: str,
    user: str,
    *,
    images: list[bytes] | None = None,
    vision: bool = False,
    max_tokens: int = 1500,
) -> tuple[T, str]:
    """Return (validated object, model name)."""
    model = settings.vision_model if vision else settings.llm_model
    if not settings.llm_base_url or not model:
        raise LLMError("LLM not configured")

    schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=False)
    system_full = (
        f"{system}\n\nRespond ONLY with a single JSON object (no prose, no markdown) that matches this JSON schema:\n{schema_json}"
    )
    if images:
        content: list | str = [{"type": "text", "text": user}]
        for img in images[:3]:
            b64 = base64.b64encode(img).decode("ascii")
            content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
    else:
        content = user

    messages = [{"role": "system", "content": system_full}, {"role": "user", "content": content}]
    last_error = ""
    for attempt in range(2):
        try:
            kwargs = dict(model=model, messages=messages, temperature=0.1, max_tokens=max_tokens)
            try:
                resp = _get_client().chat.completions.create(response_format={"type": "json_object"}, **kwargs)
            except Exception as exc:  # some servers reject response_format (esp. with images) - retry without it
                if "response_format" in str(exc) or "json" in str(exc).lower():
                    resp = _get_client().chat.completions.create(**kwargs)
                else:
                    raise
            text = resp.choices[0].message.content or ""
            return schema.model_validate_json(_extract_json(text)), model
        except ValidationError as exc:
            last_error = f"Invalid JSON structure: {exc.errors()[:3]}"
            messages = messages + [
                {"role": "user", "content": f"Your previous answer did not match the schema ({last_error}). Return corrected JSON only."}
            ]
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            log.warning("LLM call failed (attempt %s): %s", attempt + 1, last_error)
            if attempt == 1:
                break
    raise LLMError(last_error)


def embed_texts(texts: list[str]) -> list[list[float]] | None:
    """Optional remote embeddings (OpenAI-compatible /embeddings). Returns None when not configured."""
    if not (settings.embedding_base_url and settings.embedding_model):
        return None
    from openai import OpenAI

    client = OpenAI(base_url=settings.embedding_base_url, api_key=settings.embedding_api_key or "not-needed", timeout=30)
    resp = client.embeddings.create(model=settings.embedding_model, input=texts)
    return [d.embedding for d in resp.data]
