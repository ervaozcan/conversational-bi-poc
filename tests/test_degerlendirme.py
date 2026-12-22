import json

import pandas as pd

from eval.degerlendir import sonuc_dogru, soruyu_calistir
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
