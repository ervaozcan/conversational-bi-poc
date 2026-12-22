import json

import pandas as pd

from eval.degerlendir import siralama_dogru, sonuc_dogru, soruyu_calistir
from providers.local_duckdb import LocalDuckDBProvider

SORULAR = json.load(open("eval/sorular.json", encoding="utf-8"))


def test_referans_sorgulari_calisir_ve_bos_donmez():
    db = LocalDuckDBProvider("data/sales_data.csv")
    assert len(SORULAR) == 30
    for s in SORULAR:
        if s["tur"] == "veri":
            assert db.run_query(s["referans_sql"]).notna().all(axis=None), s["id"]


def test_karsilastirma():
    b = pd.DataFrame({"x": ["Ege", "Marmara"], "y": [10.0, 22.47]})
    assert sonuc_dogru(b, pd.DataFrame({"ciro": [22.5, 10], "adet": [3, 4], "bolge": ["Marmara", "Ege"]}))
    assert not sonuc_dogru(b, pd.DataFrame({"x": ["Ege", "Marmara"], "y": [10, 25]}))
    assert not sonuc_dogru(b, b.head(1))
    assert not sonuc_dogru(b, None)


def test_en_yuksek_en_dusuk_sorulari():
    db = LocalDuckDBProvider("data/sales_data.csv")
    sirali = [s for s in SORULAR if s.get("siralama")]
    assert [s["id"] for s in sirali] == [9, 10]
    for s in sirali:
        tam = db.run_query(s["referans_sql"])
        assert siralama_dogru(tam, tam.head(1)) and siralama_dogru(tam, tam.head(3)) and siralama_dogru(tam, tam)
        assert not siralama_dogru(tam, tam.iloc[::-1])      # ters sıralama
        assert not siralama_dogru(tam, tam.iloc[1:2])       # yanlış şehir/bölge
        assert not siralama_dogru(tam, tam.head(1).iloc[:, :1])  # ciro eksik
        assert not siralama_dogru(tam, tam.head(0)) and not siralama_dogru(tam, None)


def test_sahte_ajanla_akis():
    db = LocalDuckDBProvider("data/sales_data.csv")

    class SahteAjan:
        sql = ""
        def chat(self, soru, gecmis):
            return "cevap", db.run_query(self.sql), None, self.sql

    ajan = SahteAjan()
    for s in (s for s in SORULAR if s["tur"] == "veri"):
        ajan.sql = s["referans_sql"]
        assert soruyu_calistir(ajan, db, s)["sonuc"] == "DOĞRU"
        ajan.sql = "SELECT -1"
        assert soruyu_calistir(ajan, db, s)["sonuc"] == "YANLIŞ"


def test_hatada_durur_ve_devam_eder(tmp_path, monkeypatch, capsys):
    import ai.agent
    import eval.degerlendir as d

    kota_dolu, sorulan = [True], []

    class SahteAjan:
        def __init__(self, saglayici):
            self.db = saglayici
        def chat(self, soru, gecmis):
            sorulan.append(soru)
            if kota_dolu[0] and len(sorulan) > 2:
                raise RuntimeError("429 RESOURCE_EXHAUSTED")
            return "cevap", self.db.run_query("SELECT SUM(Toplam_Ciro) FROM sales"), None, "sql"

    monkeypatch.setattr(ai.agent, "BIAgent", SahteAjan)
    monkeypatch.setattr(d, "SONUCLAR", tmp_path / "sonuclar.csv")

    monkeypatch.setattr("sys.argv", ["x", "--bekle", "0"])
    d.main()
    assert len(sorulan) == 5  # 2 cevap + üst üste 3 hata
    assert "kota doldu" in capsys.readouterr().out
    assert set(d.onceki_sonuclar()) == {1, 2}  # 2 yanlış olsa da korunur

    kota_dolu[0], sorulan[:] = False, []
    monkeypatch.setattr("sys.argv", ["x", "--bekle", "0", "--devam"])
    d.main()
    assert SORULAR[0]["soru"] not in sorulan and SORULAR[1]["soru"] not in sorulan
    assert len(d.onceki_sonuclar()) == 30
    assert "Doğruluk: 1/24" in capsys.readouterr().out
