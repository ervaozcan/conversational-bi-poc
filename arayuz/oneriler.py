"""Örnek sorular. Yüklenen dosyada kolonlara bakılarak üretilir; Gemini'ye istek gönderilmez."""
import pandas as pd
from pandas.api import types as tip

from arayuz.panel import kimlik_mi

# Depodaki örnek satış verisinin soruları: (düğme yazısı, soru)
SATIS_SORULARI = [
    ("📍 Bölgesel Ciro", "Bölgelere göre toplam tutar dağılımını bar chart olarak göster."),
    ("🏷️ Kategori Dağılımı", "Kategorilere göre satış adedi dağılımını pie chart ile göster."),
    ("🏆 En Çok Satanlar", "En çok ciro getiren ilk 5 ürünü bar chart olarak listele."),
]
MAKS_GRUP = 20  # daha çok farklı değer varsa (ör. ad soyad) kolon gruplamaya uygun değildir


def ornek_sorular(df: pd.DataFrame) -> list:
    """Kolon tiplerine uyan en çok 3 (düğme yazısı, soru) döner."""
    grup = olcu = tarih = None
    for kolon in df.columns:
        seri = df[kolon].dropna()
        cesit = seri.nunique()
        if cesit < 2 or kimlik_mi(kolon):
            continue
        if tip.is_datetime64_any_dtype(seri):
            if tarih is None and seri.dt.strftime("%Y-%m").nunique() > 1:
                tarih = kolon
        elif tip.is_numeric_dtype(seri) and not tip.is_bool_dtype(seri):
            olcu = olcu or kolon
        elif cesit <= MAKS_GRUP and cesit < len(seri):
            grup = grup or kolon

    sorular = []
    if grup:
        sorular.append((f"📊 {grup} Dağılımı", f"{grup} kolonuna göre kayıt sayısını bar chart olarak göster."))
    if grup and olcu:
        # Toplam yerine ortalama: yaş veya birim fiyat gibi kolonların toplamı anlamsızdır
        sorular.append((f"⚖️ Ortalama {olcu}", f"{grup} kolonuna göre ortalama {olcu} değerini bar chart olarak göster."))
    if tarih:
        sorular.append(("📈 Aylık Değişim", f"{tarih} kolonuna göre aylık kayıt sayısını line chart olarak göster."))
    if olcu:
        sorular.append((f"🏆 En Yüksek {olcu}", f"{olcu} değeri en yüksek 5 kaydı listele."))
    sorular.append(("🔢 Kayıt Sayısı", "Toplam kaç kayıt var?"))
    return sorular[:3]
