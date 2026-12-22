"""Gemini kullanımının ölçümü: istek sayısı, token, süre ve tahmini maliyet.

Token sayıları tahmin değildir, Gemini'nin her cevapla döndürdüğü usage_metadata alanından okunur;
bu yüzden ölçüm ek istek harcamaz. Maliyet ise ücretli tarifeye göre hesaplanır:
ücretsiz kotada gerçekte ödenen tutar 0'dır.
"""
from dataclasses import dataclass
from datetime import date

# 1 milyon token başına USD: (geçerlilik başlangıcı, girdi, önbellekten okunan girdi, çıktı)
# Kaynak: https://ai.google.dev/gemini-api/docs/pricing (Standard, ücretli tarife)
_FLASH = [
    (date.min, 0.75, 0.075, 3.75),
    (date(2027, 1, 1), 1.50, 0.15, 7.50),
]
_FLASH_LITE = [(date.min, 0.30, 0.03, 2.50)]
FIYATLAR = {"gemini-3.5-flash-lite": _FLASH_LITE, "gemini-3.8-flash": _FLASH, "gemini-3.6-flash": _FLASH}


def maliyet_hesapla(model: str, girdi: int, onbellek: int, cikti: int, dusunme: int, gun: date = None):
    """USD tutar; modelin fiyatı tabloda yoksa None (0 yazmak yanıltıcı olurdu)."""
    if model not in FIYATLAR:
        return None
    gun = gun or date.today()
    _, f_girdi, f_onbellek, f_cikti = [f for f in FIYATLAR[model] if f[0] <= gun][-1]
    # Önbellekten okunan token'lar girdi sayısının içindedir; düşünme token'ları çıktı fiyatındandır
    return ((girdi - onbellek) * f_girdi + onbellek * f_onbellek + (cikti + dusunme) * f_cikti) / 1_000_000


@dataclass
class Kullanim:
    """Bir veya daha fazla Gemini isteğinin toplamı."""
    istek: int = 0
    girdi: int = 0
    onbellek: int = 0
    cikti: int = 0
    dusunme: int = 0
    gemini_sn: float = 0.0
    maliyet_usd: float | None = 0.0  # None: en az bir isteğin maliyeti bilinmiyor

    @property
    def token(self) -> int:
        return self.girdi + self.cikti + self.dusunme

    @classmethod
    def yanittan(cls, model: str, yanit, sure_sn: float) -> "Kullanim":
        u = getattr(yanit, "usage_metadata", None)
        if u is None:
            return cls(istek=1, gemini_sn=sure_sn, maliyet_usd=None)
        sayilar = {
            "girdi": (u.prompt_token_count or 0) + (u.tool_use_prompt_token_count or 0),
            "onbellek": u.cached_content_token_count or 0,
            "cikti": u.candidates_token_count or 0,
            "dusunme": u.thoughts_token_count or 0,
        }
        return cls(istek=1, gemini_sn=sure_sn, maliyet_usd=maliyet_hesapla(model, **sayilar), **sayilar)

    def __add__(self, diger: "Kullanim") -> "Kullanim":
        maliyetler = (self.maliyet_usd, diger.maliyet_usd)
        return Kullanim(
            istek=self.istek + diger.istek,
            girdi=self.girdi + diger.girdi,
            onbellek=self.onbellek + diger.onbellek,
            cikti=self.cikti + diger.cikti,
            dusunme=self.dusunme + diger.dusunme,
            gemini_sn=self.gemini_sn + diger.gemini_sn,
            maliyet_usd=None if None in maliyetler else sum(maliyetler),
        )

    def ozet(self) -> str:
        # Dolar işareti yerine USD: Streamlit iki $ arasını formül sanıyor
        maliyet = "maliyet bilinmiyor" if self.maliyet_usd is None else f"~{self.maliyet_usd:.4f} USD"
        return f"{self.istek} istek · {self.token:,} token · {maliyet}".replace(",", ".")
