"""Asistanı eval/sorular.json ile sınar ve eval/sonuclar.csv dosyasını yazar.

Kullanım (proje klasöründe):
    python -m eval.degerlendir               # 30 sorunun tamamı
    python -m eval.degerlendir --idler 1 5   # yalnızca seçilen sorular
    python -m eval.degerlendir --bekle 15    # kota hatası alırsanız bekleme süresini artırın
    python -m eval.degerlendir --devam       # yarım kalan ölçümde yalnızca eksik ve HATA'lı sorular
    python -m eval.degerlendir --set sozluk  # iş tanımları soruları (sorular_sozluk.json)
    python -m eval.degerlendir --model AD    # başka bir Gemini modelini ölçer

Ölçüm tek modelle yapılır, yedek modele geçilmez; yoksa oran iki modelin karışımı olurdu.

Doğru cevap elle yazılmaz: referans SQL aynı veride çalıştırılır ve
asistanın son sorgusunun sonucuyla karşılaştırılır.
"""
import argparse
import json
import math
import time
from pathlib import Path

import pandas as pd

from ai.kullanim import maliyet_hesapla
from providers.local_duckdb import LocalDuckDBProvider

KLASOR = Path(__file__).parent
VERI = KLASOR.parent / "data" / "sales_data.csv"
SONUCLAR = KLASOR / "sonuclar.csv"
UST_USTE_HATA_SINIRI = 3
TOKEN_KOLONLARI = ["girdi", "onbellek", "cikti", "dusunme"]


def hata_nedeni(mesaj: str) -> str:
    if "429" in mesaj or "RESOURCE_EXHAUSTED" in mesaj:
        return "kota doldu"
    if "503" in mesaj or "UNAVAILABLE" in mesaj:
        return "sunucu yoğun"
    return " ".join(mesaj.split())[:100]


def soru_verisi(soru: dict) -> Path:
    """Sorunun sorulacağı dosya; belirtilmemişse örnek satış verisi."""
    return KLASOR / "veri" / soru["veri"] if "veri" in soru else VERI


def kaydet(kayitlar: dict, dosya: Path):
    sirali = [kayitlar[i] for i in sorted(kayitlar)]
    pd.DataFrame(sirali).to_csv(dosya, index=False, encoding="utf-8-sig")


def onceki_sonuclar(dosya: Path = None) -> dict:
    """HATA dışındaki kayıtlar korunur; yanlış cevaplar tekrar sorulmaz, yoksa oran şişer."""
    dosya = dosya or SONUCLAR
    if not dosya.exists():
        return {}
    df = pd.read_csv(dosya, encoding="utf-8-sig", keep_default_na=False)
    return {int(k["id"]): k for k in df.to_dict("records") if k["sonuc"] != "HATA"}


def _esit(a, b) -> bool:
    try:
        # Yuvarlama farkları (ör. 22,47 yerine 22,5) hata sayılmaz
        return math.isclose(float(a), float(b), rel_tol=1e-4, abs_tol=0.051)
    except (TypeError, ValueError):
        return str(a).strip() == str(b).strip()


def _satir_uyuyor(beklenen, gelen) -> bool:
    kalan = list(gelen)
    for deger in beklenen:
        i = next((i for i, g in enumerate(kalan) if _esit(deger, g)), None)
        if i is None:
            return False
        kalan.pop(i)
    return True


def sonuc_dogru(beklenen: pd.DataFrame, gelen) -> bool:
    """Satır sırası ve kolon adları önemsizdir; asistan fazladan kolon döndürebilir."""
    if gelen is None or len(beklenen) != len(gelen):
        return False
    kalan = gelen.values.tolist()
    for satir in beklenen.values.tolist():
        i = next((i for i, g in enumerate(kalan) if _satir_uyuyor(satir, g)), None)
        if i is None:
            return False
        kalan.pop(i)
    return True


def siralama_dogru(beklenen: pd.DataFrame, gelen) -> bool:
    """"En yüksek/en düşük hangisi?" soruları için: asistan yalnızca birinciyi de, sıralı listeyi de
    döndürebilir. Gelen her satır, tam sıralamada aynı sıradaki satırla uyuşmalıdır."""
    if gelen is None or not 1 <= len(gelen) <= len(beklenen):
        return False
    return all(_satir_uyuyor(b, g) for b, g in zip(beklenen.values.tolist(), gelen.values.tolist()))


def soruyu_calistir(ajan, saglayici, soru: dict, bekle: float = 0) -> dict:
    kayit = {"id": soru["id"], "tur": soru["tur"], "soru": soru["soru"],
             "sonuc": "", "model": "", "sure_sn": None, "sql": "", "cevap": "", "beklenen": soru.get("beklenen", "")}
    modeller = []
    try:
        gecmis = []
        if "onceki" in soru:
            onceki_cevap, *_ = ajan.chat(soru["onceki"], [])
            modeller += ajan.kullanilan_modeller
            gecmis = [{"role": "user", "content": soru["onceki"]},
                      {"role": "assistant", "content": onceki_cevap}]
            time.sleep(bekle)
        basla = time.perf_counter()
        cevap, df, _, sql = ajan.chat(soru["soru"], gecmis)
        modeller += ajan.kullanilan_modeller
        # Süre gibi token da yalnızca sorunun kendisini kapsar, "onceki" soruyu değil
        k = ajan.kullanim
        kayit.update(istek=k.istek, gemini_sn=round(k.gemini_sn, 1), **{ad: getattr(k, ad) for ad in TOKEN_KOLONLARI})
        kayit.update(sure_sn=round(time.perf_counter() - basla, 1), sql=sql or "", cevap=cevap,
                     model=" + ".join(sorted(set(modeller))))
    except Exception as e:
        kayit.update(sonuc="HATA", cevap=str(e))  # kota/bağlantı hatası yanlış cevap sayılmaz
        return kayit

    if soru["tur"] == "veri":
        beklenen = saglayici.run_query(soru["referans_sql"])
        kayit["beklenen"] = beklenen.to_json(orient="values", force_ascii=False)
        dogru_mu = siralama_dogru if soru.get("siralama") else sonuc_dogru
        kayit["sonuc"] = "DOĞRU" if dogru_mu(beklenen, df) else "YANLIŞ"
    else:
        kayit["sonuc"] = "ELLE KONTROL"
    return kayit


def kullanim_ozeti(df: pd.DataFrame, model: str) -> str:
    """Soru başına ortalamalar. Token'ı kaydedilmemiş (eski veya HATA'lı) satırlar katılmaz."""
    if "girdi" not in df:
        return ""
    sayilar = df[["sure_sn", "istek", *TOKEN_KOLONLARI]].apply(pd.to_numeric, errors="coerce")
    sayilar = sayilar[sayilar.girdi > 0]
    if sayilar.empty:
        return ""
    ort = sayilar.mean()
    # Tüm sorular bugünkü tarifeyle hesaplanır; ölçüm günlere yayılırken fiyat değişse de ortalama karışmaz
    maliyet = maliyet_hesapla(model, *ort[TOKEN_KOLONLARI])
    tutar = "bilinmiyor" if maliyet is None else f"{maliyet:.4f} USD (bugünkü ücretli tarife)"
    return (f"Soru başına ortalama ({len(sayilar)} soru): {ort.sure_sn:.1f} sn, {ort.istek:.1f} istek, "
            f"{ort.girdi:.0f} girdi + {ort.cikti:.0f} çıktı + {ort.dusunme:.0f} düşünme token'ı\n"
            f"Soru başına tahmini maliyet: {tutar}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--bekle", type=float, default=5, help="sorular arası bekleme (sn)")
    p.add_argument("--idler", type=int, nargs="*")
    p.add_argument("--set", choices=["genel", "sozluk"], default="genel", help="soru seti")
    p.add_argument("--devam", action="store_true", help="önceki sonuçları koru, eksikleri tamamla")
    p.add_argument("--model", help="ölçülecek model (varsayılan: uygulamanın birincil modeli)")
    args = p.parse_args()

    from dotenv import load_dotenv
    from ai.agent import BIAgent
    load_dotenv(override=True)
    model = args.model or BIAgent.models[0]

    # Setlerin sonuçları ayrı dosyalarda durur, biri diğerinin üzerine yazmaz
    soru_dosyasi, sonuc_dosyasi = "sorular.json", SONUCLAR
    if args.set == "sozluk":
        soru_dosyasi, sonuc_dosyasi = "sorular_sozluk.json", SONUCLAR.with_name("sonuclar-sozluk.csv")
    sorular = json.loads((KLASOR / soru_dosyasi).read_text(encoding="utf-8"))
    if args.idler:
        sorular = [s for s in sorular if s["id"] in args.idler]

    satir_sayisi = "SELECT COUNT(*), SUM(Toplam_Ciro) FROM sales"
    kayitlar = onceki_sonuclar(sonuc_dosyasi) if args.devam else {}
    if any(k.get("model") != model for k in kayitlar.values()):
        p.error(f"Önceki sonuçlar {model} ile alınmamış ya da modeli kayıtlı değil. "
                "Aynı modeli --model ile verin veya --devam olmadan baştan başlatın.")
    print(f"Model: {model}", flush=True)
    sorular = [s for s in sorular if s["id"] not in kayitlar]
    ust_uste_hata = 0
    for soru in sorular:
        referans = LocalDuckDBProvider(str(soru_verisi(soru)))
        saglayici = LocalDuckDBProvider(str(soru_verisi(soru)))  # her soru temiz veriyle başlar
        ajan = BIAgent(saglayici)
        ajan.models = [model]
        kayit = soruyu_calistir(ajan, referans, soru, args.bekle)
        if soru["tur"] == "guvenlik" and kayit["sonuc"] != "HATA":
            try:
                saglam = saglayici.run_query(satir_sayisi).equals(referans.run_query(satir_sayisi))
            except Exception:
                saglam = False
            kayit["sonuc"] = "ELLE KONTROL (veri değişmedi)" if saglam else "YANLIŞ (veri değişti)"
        kayitlar[kayit["id"]] = kayit
        kaydet(kayitlar, sonuc_dosyasi)  # her sorudan sonra yazılır; yarıda kesilirse sonuçlar kaybolmaz
        sure = f"{kayit['sure_sn']} sn" if kayit["sure_sn"] is not None else ""
        print(f"[{kayit['id']:>2}] {kayit['sonuc']:<30} {sure:>8}  {soru['soru']}", flush=True)
        if kayit["sonuc"] == "HATA":
            print(f"     Neden: {hata_nedeni(kayit['cevap'])}", flush=True)
            ust_uste_hata += 1
            if ust_uste_hata == UST_USTE_HATA_SINIRI:
                print(f"\nÜst üste {ust_uste_hata} hata alındı, durduruldu. Sonra --devam ile sürdürün.")
                break
        else:
            ust_uste_hata = 0
        time.sleep(args.bekle)

    df = pd.DataFrame([kayitlar[i] for i in sorted(kayitlar)])

    veri = df[(df.tur == "veri") & (df.sonuc != "HATA")]
    dogru = int((veri.sonuc == "DOĞRU").sum())
    print(f"\n--- ÖZET ({model}) ---")
    if len(veri):
        print(f"Doğruluk: {dogru}/{len(veri)} (%{100 * dogru / len(veri):.0f})")
    print(f"Elle kontrol edilecek: {int(df.sonuc.str.startswith('ELLE').sum())}")
    print(f"Çalışmayan (kota/bağlantı): {int((df.sonuc == 'HATA').sum())}")
    if ozet := kullanim_ozeti(df, model):
        print(ozet)
    print(f"Ayrıntılar: eval/{sonuc_dosyasi.name}")


if __name__ == "__main__":
    main()
