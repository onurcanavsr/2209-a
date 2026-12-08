import logging

import httpx

from .base import STTError, STTProvider
from .vocab import birlestir, prompt_for, wake_keywords, wake_prompt

log = logging.getLogger(__name__)


class OpenAISTT(STTProvider):
    """OpenAI /v1/audio/transcriptions. Tarayıcı kayıtları (webm/mp4) doğrudan kabul edilir, ffmpeg gerekmez."""
    name = "openai"

    def __init__(self, api_key: str, model: str = "gpt-transcribe", language: str = "tr", hints: bool = True,
                 timeout: float = 20.0, http_client: httpx.AsyncClient | None = None):
        from openai import AsyncOpenAI
        self.model, self.language, self.hints = model, language, hints
        self.client = AsyncOpenAI(api_key=api_key, timeout=timeout, max_retries=1, http_client=http_client)

    def _variants(self, hints: list[str] | None = None, language: str | None = None, wake: bool = False) -> list[dict]:
        """Sırayla denenir. Yeni modellerin ipucu alanlarını (keywords/languages) kabul etmemesi durumunda
        daha sade isteğe düşülür; böylece parametre uyumsuzluğu özelliği tümüyle bozmaz."""
        lang = language if language in ("tr", "en") else self.language
        v: list[dict] = []
        if self.hints:
            prompt = wake_prompt(lang) if wake else prompt_for(hints, lang)
            kw = wake_keywords(lang) if wake else birlestir(hints, lang)
            v.append({"prompt": prompt, "extra_body": {"keywords": kw, "languages": [lang]}})
            v.append({"prompt": prompt, "language": lang})
        v.append({"language": lang})
        return v

    async def transcribe(self, audio: bytes, filename: str, mime: str, hints: list[str] | None = None,
                         language: str | None = None, wake: bool = False) -> str:
        import openai
        last: Exception | None = None
        for extra in self._variants(hints, language, wake):
            try:
                r = await self.client.audio.transcriptions.create(
                    model=self.model, file=(filename, audio, mime), **extra)
                return (getattr(r, "text", "") or "").strip()
            except openai.BadRequestError as e:   # parametre reddedildi → daha sade istekle yeniden dene
                last = e
                log.warning("STT isteği reddedildi (%s), sade istek deneniyor", type(e).__name__)
                continue
            except Exception as e:
                raise STTError(type(e).__name__) from e
        raise STTError(type(last).__name__ if last else "STT")
