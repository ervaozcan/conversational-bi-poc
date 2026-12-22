"""Yüklenen CSV/Excel dosyasını tabloya çevirir. Diske bir şey yazmaz."""
import io
from pathlib import Path

import pandas as pd


class DosyaOkunamadi(ValueError):
    """Mesajı doğrudan kullanıcıya gösterilir."""


def _metne_cevir(icerik: bytes) -> str:
    try:
        return icerik.decode("utf-8-sig")
    except UnicodeDecodeError:
        return icerik.decode("cp1254")  # Windows'un Türkçe kodlaması


def _csv_oku(icerik: bytes) -> pd.DataFrame:
    metin = _metne_cevir(icerik)
    baslik = metin.lstrip().split("\n", 1)[0]
    ayrac = max([",", ";", "\t"], key=baslik.count)
    # Türkçe Excel ';' ile ayırır, çünkü virgül ondalık işaretidir (10,5)
    return pd.read_csv(io.StringIO(metin), sep=ayrac, decimal="," if ayrac == ";" else ".")


def dosya_oku(ad: str, icerik: bytes) -> pd.DataFrame:
    try:
        if Path(ad).suffix.lower() == ".csv":
            df = _csv_oku(icerik)
        else:
            df = pd.read_excel(io.BytesIO(icerik))
    except Exception as e:
        raise DosyaOkunamadi(f"'{ad}' okunamadı. Dosyanın geçerli bir CSV veya Excel olduğunu kontrol edin.") from e
    if df.empty:
        raise DosyaOkunamadi(f"'{ad}' içinde veri satırı yok.")
    return df
