from typing import AsyncIterator

from anthropic import AsyncAnthropic

from .base import LLMProvider


class AnthropicProvider(LLMProvider):
    def __init__(self, api_key: str, model: str):
        self.client = AsyncAnthropic(api_key=api_key)
        self.model = model

    def _thinking(self) -> dict:
        """Sonnet 5 / 5.5 varsayılan olarak "düşünür" ve düşünme de max_tokens'tan harcanır;
        sınır düşükse metin boş ya da yarım kalır. Bu yüzden ön düşünme kapatılır."""
        if self.model.startswith("claude-sonnet-5-5"):
            return {"extra_body": {"thinking": {"type": "between_tools"}}}
        if self.model == "claude-sonnet-5":
            return {"extra_body": {"thinking": {"type": "disabled"}}}
        return {}

    async def complete(self, system: str, prompt: str, max_tokens: int = 1500) -> str:
        msg = await self.client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            **self._thinking(),
        )
        return "".join(b.text for b in msg.content if b.type == "text")

    async def stream(self, system: str, prompt: str, max_tokens: int = 1500) -> AsyncIterator[str]:
        async with self.client.messages.stream(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            **self._thinking(),
        ) as s:
            async for text in s.text_stream:
                yield text
