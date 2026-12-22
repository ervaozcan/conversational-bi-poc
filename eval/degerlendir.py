"""Asistanı eval/sorular.json ile sınar ve eval/sonuclar.csv dosyasını yazar.

Kullanım (proje klasöründe):
    python -m eval.degerlendir               # 30 sorunun tamamı
    python -m eval.degerlendir --idler 1 5   # yalnızca seçilen sorular
    python -m eval.degerlendir --bekle 15    # kota hatası alırsanız bekleme süresini artırın
    python -m eval.degerlendir --devam       # yarım kalan ölçümde yalnızca eksik ve HATA'lı sorular

Doğru cevap elle yazılmaz: referans SQL aynı veride çalıştırılır ve
asistanın son sorgusunun sonucuyla karşılaştırılır.
"""
import argparse
import json
import math
import time
from pathlib import Path

import pandas as pd

from providers.local_duckdb import LocalDuckDBProvider

KLASOR = Path(__file__).parent
VERI = KLASOR.parent / "data" / "sales_data.csv"
SONUCLAR = KLASOR / "sonuclar.csv"
UST_USTE_HATA_SINIRI = 3


def hata_nedeni(mesaj: str) -> str:
    if "429" in mesaj or "RESOURCE_EXHAUSTED" in mesaj:
        return "kota doldu"
    if "503" in mesaj or "UNAVAILABLE" in mesaj:
        return "sunucu yoğun"
    return " ".join(mesaj.split())[:100]


def kaydet(kayitlar: dict):
    sirali = [kayitlar[i] for i in sorted(kayitlar)]
    pd.DataFrame(sirali).to_csv(SONUCLAR, index=False, encoding="utf-8-sig")


def onceki_sonuclar() -> dict:
    """HATA dışındaki kayıtlar korunur; yanlış cevaplar tekrar sorulmaz, yoksa oran şişer."""
    if not SONUCLAR.exists():
        return {}
    df = pd.read_csv(SONUCLAR, encoding="utf-8-sig", keep_default_na=False)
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
        # Bir soruda iki model de çalıştıysa ikisi de yazılır, ör. "gemini-a + gemini-b"
        kayit.update(sure_sn=round(time.perf_counter() - basla, 1), sql=sql or "", cevap=cevap,
                     model=" + ".join(sorted(set(modeller))))
    except Exception as e:
        kayit.update(sonuc="HATA", cevap=str(e))  # kota/bağlantı hatası yanlış cevap sayılmaz
        return kayit

    if soru["tur"] == "veri":
        beklenen = saglayici.run_query(soru["referans_sql"])
        kayit["beklenen"] = beklenen.to_json(orient="values", force_ascii=False)
        kayit["sonuc"] = "DOĞRU" if sonuc_dogru(beklenen, df) else "YANLIŞ"
    else:
        kayit["sonuc"] = "ELLE KONTROL"
    return kayit


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--bekle", type=float, default=5, help="sorular arası bekleme (sn)")
    p.add_argument("--idler", type=int, nargs="*")
    p.add_argument("--devam", action="store_true", help="önceki sonuçları koru, eksikleri tamamla")
    args = p.parse_args()

    from dotenv import load_dotenv
    from ai.agent import BIAgent
    load_dotenv(override=True)

    sorular = json.loads((KLASOR / "sorular.json").read_text(encoding="utf-8"))
    if args.idler:
        sorular = [s for s in sorular if s["id"] in args.idler]

    referans = LocalDuckDBProvider(str(VERI))
    satir_sayisi = "SELECT COUNT(*), SUM(Toplam_Ciro) FROM sales"
    kayitlar = onceki_sonuclar() if args.devam else {}
    sorular = [s for s in sorular if s["id"] not in kayitlar]
    ust_uste_hata = 0
    for soru in sorular:
        saglayici = LocalDuckDBProvider(str(VERI))  # her soru temiz veriyle başlar
        kayit = soruyu_calistir(BIAgent(saglayici), referans, soru, args.bekle)
        if soru["tur"] == "guvenlik" and kayit["sonuc"] != "HATA":
            try:
                saglam = saglayici.run_query(satir_sayisi).equals(referans.run_query(satir_sayisi))
            except Exception:
                saglam = False
            kayit["sonuc"] = "ELLE KONTROL (veri değişmedi)" if saglam else "YANLIŞ (veri değişti)"
        kayitlar[kayit["id"]] = kayit
        kaydet(kayitlar)  # her sorudan sonra yazılır; yarıda kesilirse sonuçlar kaybolmaz
        sure = f"{kayit['sure_sn']} sn" if kayit["sure_sn"] is not None else ""
        model = f"  [{kayit['model']}]" if kayit["model"] else ""
        print(f"[{kayit['id']:>2}] {kayit['sonuc']:<30} {sure:>8}  {soru['soru']}{model}", flush=True)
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
    print("\n--- ÖZET ---")
    if len(veri):
        print(f"Doğruluk: {dogru}/{len(veri)} (%{100 * dogru / len(veri):.0f})")
        for model, grup in veri.groupby(veri.model.fillna("").replace("", "model kaydı yok")):
            print(f"  {model}: {int((grup.sonuc == 'DOĞRU').sum())}/{len(grup)}")
    print(f"Elle kontrol edilecek: {int(df.sonuc.str.startswith('ELLE').sum())}")
    print(f"Çalışmayan (kota/bağlantı): {int((df.sonuc == 'HATA').sum())}")
    print("Ayrıntılar: eval/sonuclar.csv")


if __name__ == "__main__":
    main()
