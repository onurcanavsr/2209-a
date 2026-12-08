from abc import ABC, abstractmethod


class STTError(Exception):
    """Sağlayıcı hatası. İleti kullanıcıya GÖSTERİLMEZ (anahtar parçası içerebilir); yalnızca günlüğe türü yazılır."""


class STTProvider(ABC):
    name = "base"

    @abstractmethod
    async def transcribe(self, audio: bytes, filename: str, mime: str, hints: list[str] | None = None,
                         language: str | None = None, wake: bool = False) -> str:
        """Kısa bir ses kaydını (komut) metne çevirir (language: 'tr' | 'en'; verilmezse sağlayıcının varsayılanı).
        Konuşma yoksa boş metin döner.
        `wake=True`: klip bir komut değil, "Hey Asistan" uyandırma cümlesi (ve varsa hemen ardından kısa bir komut) olabilir. `hints`: kullanıcının kendi belge başlıkları gibi tanımayı kolaylaştıran özel adlar."""
