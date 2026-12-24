import json

import pytest

from ai.agent import BIAgent
from ai.sozluk import METRIKLER, sozluk_metni
from eval.degerlendir import VERI, soru_verisi
from providers.local_duckdb import LocalDuckDBProvider

METRIK = {m.ad: m for m in METRIKLER}
SORULAR = json.load(open("eval/sorular_sozluk.json", encoding="utf-8"))
KOLONLU = "eval/veri/iade_kolonlu.csv"


def hesapla(dosya, ad, **kolonlar):
    return LocalDuckDBProvider(dosya).run_query(f"SELECT {METRIK[ad].sql(**kolonlar)} FROM sales").iloc[0, 0]


def test_ayni_tanim_farkli_kolon_adlariyla_calisir():
    assert hesapla(str(VERI), "Sepet ortalaması", ciro="Toplam_Ciro", siparis_no="Siparis_ID") == \
        LocalDuckDBProvider(str(VERI)).run_query("SELECT AVG(Toplam_Ciro) FROM sales").iloc[0, 0]
    # 55.000 ciro, 8 satır ama 5 fiş
    assert hesapla(KOLONLU, "Sepet ortalaması", ciro="tutar", siparis_no="fis_no") == 11000


def test_net_ciro_ve_iade_orani():
    # 55.000 - 13.500 iade - 2.000 iskonto; boş hücreler sonucu bozmaz
    assert hesapla(KOLONLU, "Net ciro", ciro="tutar", iade_tutari="iade_bedeli", indirim_tutari="iskonto") == 39500
    # 30 adetten 5'i iade
    assert hesapla(KOLONLU, "İade oranı (%)", iade_adedi="return_qty", satis_adedi="adet") == pytest.approx(100 * 5 / 30)


def test_iade_durum_kolonundan_hesaplanir():
    oran = hesapla("eval/veri/iade_durumlu.csv", "İade oranı (%)", satis_adedi="adet",
                   iade_adedi="CASE WHEN islem_durumu = 'İade' THEN adet END")
    assert oran == 15  # 20 adetten 3'ü


def test_sozluk_modele_gonderilir(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    ajan = BIAgent(LocalDuckDBProvider(KOLONLU))
    gonderilen = {}

    class Dur(Exception):
        pass

    def sahte(**kwargs):
        gonderilen.update(kwargs)
        raise Dur

    monkeypatch.setattr(ajan.client.models, "generate_content", sahte)
    with pytest.raises(Dur):
        ajan.chat("Net ciro ne kadar?", [])
    prompt = gonderilen["config"].system_instruction
    assert sozluk_metni() in prompt and "return_qty (BIGINT)" in prompt


def test_sozluk_sorularinin_referanslari_calisir():
    for s in SORULAR:
        db = LocalDuckDBProvider(str(soru_verisi(s)))
        if s["tur"] == "veri":
            assert db.run_query(s["referans_sql"]).notna().all(axis=None), s["id"]
