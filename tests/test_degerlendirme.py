import json

import pandas as pd
import pytest

from ai.kullanim import Kullanim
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
        kullanilan_modeller = ["model-a"]
        kullanim = Kullanim()
        def chat(self, soru, gecmis):
            return "cevap", db.run_query(self.sql), None, self.sql

    ajan = SahteAjan()
    for s in (s for s in SORULAR if s["tur"] == "veri"):
        ajan.sql = s["referans_sql"]
        kayit = soruyu_calistir(ajan, db, s)
        assert (kayit["sonuc"], kayit["model"]) == ("DOĞRU", "model-a")
        ajan.sql = "SELECT -1"
        assert soruyu_calistir(ajan, db, s)["sonuc"] == "YANLIŞ"


def test_hatada_durur_ve_devam_eder(tmp_path, monkeypatch, capsys):
    import ai.agent
    import eval.degerlendir as d

    kota_dolu, sorulan = [True], []

    class SahteAjan:
        models = ["model-a", "model-b"]
        kullanim = Kullanim(istek=2, girdi=1000, cikti=100, dusunme=50)
        def __init__(self, saglayici):
            self.db = saglayici
        @property
        def kullanilan_modeller(self):
            return self.models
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

    monkeypatch.setattr("sys.argv", ["x", "--devam", "--model", "model-b"])
    with pytest.raises(SystemExit):  # farklı modelle sürdürülemez
        d.main()

    kota_dolu[0], sorulan[:] = False, []
    monkeypatch.setattr("sys.argv", ["x", "--bekle", "0", "--devam"])
    d.main()
    assert SORULAR[0]["soru"] not in sorulan and SORULAR[1]["soru"] not in sorulan
    assert len(d.onceki_sonuclar()) == 30
    assert {k["model"] for k in d.onceki_sonuclar().values()} == {"model-a"}  # yedek kullanılmadı
    cikti = capsys.readouterr().out
    assert "Doğruluk: 1/24" in cikti and "ÖZET (model-a)" in cikti


def test_yedek_model_kaydedilir(monkeypatch):
    from types import SimpleNamespace
    from google.genai.errors import APIError
    from ai.agent import BIAgent

    monkeypatch.setenv("GEMINI_API_KEY", "x")
    ajan = BIAgent(LocalDuckDBProvider("data/sales_data.csv"))
    birincil, yedek = ajan.models
    yogun = [True]

    def uret(model, contents, config):
        if model == birincil and yogun[0]:
            raise APIError(503, {"error": {"message": "yoğun", "status": "UNAVAILABLE"}})
        return SimpleNamespace(function_calls=[], text="cevap")

    monkeypatch.setattr(ajan.client.models, "generate_content", uret)
    ajan.chat("soru", [])
    assert ajan.kullanilan_modeller == [yedek]
    yogun[0] = False
    ajan.chat("soru", [])
    assert ajan.kullanilan_modeller == [birincil]
