import io

import pandas as pd
import pytest

from arayuz.dosya import DosyaOkunamadi, dosya_oku
from arayuz.panel import grafik_olustur, kisa_sayi, kpi_kartlari, tam_sayi
from providers.local_duckdb import LocalDuckDBProvider


@pytest.fixture
def db():
    return LocalDuckDBProvider("data/sales_data.csv")


def kpi(db, sql):
    return [baslik for baslik, _ in kpi_kartlari(db.run_query(sql), sql)[1:]]


@pytest.mark.parametrize("kodlama", ["utf-8", "utf-8-sig", "cp1254"])
def test_turkce_csv_okunur(kodlama):
    df = dosya_oku("satis.CSV", "Ürün;Tutar\nŞapka;10,5\nİğne;2,25\n".encode(kodlama))
    assert df["Ürün"].tolist() == ["Şapka", "İğne"]
    assert df["Tutar"].tolist() == [10.5, 2.25]


def test_virgullu_csv_ve_excel_okunur():
    assert dosya_oku("a.csv", b"Urun,Fiyat\nA,1.5\n")["Fiyat"].tolist() == [1.5]
    tampon = io.BytesIO()
    pd.DataFrame({"Ürün": ["Şapka"]}).to_excel(tampon, index=False)
    assert dosya_oku("a.xlsx", tampon.getvalue())["Ürün"].tolist() == ["Şapka"]


@pytest.mark.parametrize("ad, icerik", [("a.csv", b""), ("a.csv", b"Urun,Adet\n"), ("a.xlsx", b"bozuk")])
def test_okunamayan_dosya_anlasilir_hata_verir(ad, icerik):
    with pytest.raises(DosyaOkunamadi):
        dosya_oku(ad, icerik)


def test_yuklenen_veriler_birbirine_karismaz():
    a = LocalDuckDBProvider.tablodan(pd.DataFrame({"Tarih": ["2026-01-05"], "Adet": [1]}))
    b = LocalDuckDBProvider.tablodan(pd.DataFrame({"Tarih": ["2026-01-05"] * 2, "Adet": [5, 5]}))
    assert a.run_query("SELECT SUM(Adet) FROM sales").iloc[0, 0] == 1
    assert b.run_query("SELECT SUM(Adet) FROM sales").iloc[0, 0] == 10
    assert "Tarih (DATE)" in a.get_schema()


@pytest.mark.parametrize("ifade, beklenen", [
    ("SUM(Toplam_Ciro)", "Toplam x"),
    ("ROUND(SUM(Toplam_Ciro), 2)", "Toplam x"),
    ("CAST(COUNT(*) AS INTEGER)", "Toplam x"),
    ("AVG(Toplam_Ciro)", "En yüksek x"),
    ("COUNT(DISTINCT Sehir)", "En yüksek x"),
    ("100.0 * SUM(Kar) / SUM(Toplam_Ciro)", "En yüksek x"),
])
def test_kpi_yalnizca_toplanabilir_kolonu_toplar(db, ifade, beklenen):
    assert kpi(db, f"SELECT Bolge, {ifade} AS x FROM sales GROUP BY 1") == [beklenen]


@pytest.mark.parametrize("ek", ["GROUP BY 1 LIMIT 2", "GROUP BY 1 HAVING SUM(Kar) > 100000", "GROUP BY ROLLUP (1)"])
def test_kpi_eksik_veya_mukerrer_gruplari_toplamaz(db, ek):
    assert kpi(db, f"SELECT Bolge, SUM(Kar) AS x FROM sales {ek}") == ["En yüksek x"]


def test_kpi_degeri_ve_kolon_secimi(db):
    sql = "SELECT 7 AS Siparis_No, SUM(Toplam_Ciro) AS Teknoloji_Ciro FROM sales"
    assert kpi_kartlari(db.run_query(sql), sql)[1:] == [("Toplam Teknoloji Ciro", 4201600)]


def test_kpi_basligi_toplam_kelimesini_tekrarlamaz(db):
    assert kpi(db, "SELECT Bolge, SUM(Toplam_Ciro) AS Toplam_Ciro FROM sales GROUP BY 1") == ["Toplam Ciro"]


@pytest.mark.parametrize("sayi, kisa, tam", [
    (30, "30", "30"),
    (1234.5, "1.234,50", "1.234,50"),
    (4201600.0, "4.201.600", "4.201.600"),
    (12345678.9, "12,35 Mn", "12.345.678,90"),
    (-2.5e9, "-2,50 Mr", "-2.500.000.000"),
])
def test_sayilar_turkce_ve_karta_sigacak_bicimde(sayi, kisa, tam):
    assert (kisa_sayi(sayi), tam_sayi(sayi)) == (kisa, tam)


def test_grafik_yanlis_kolonda_none_doner(db):
    df = db.run_query("SELECT Bolge, SUM(Kar) AS Kar FROM sales GROUP BY 1")
    for tur in ("bar", "line", "pie"):
        assert grafik_olustur(df, {"chart_type": tur, "x_column": "bolge", "y_column": "KAR"}) is not None
    assert grafik_olustur(df, {"chart_type": "bar", "x_column": "Bolge", "y_column": "yok"}) is None
    assert grafik_olustur(df, {"chart_type": "radar", "x_column": "Bolge", "y_column": "Kar"}) is None


def test_bozuk_grafik_uygulamayi_kilitlemez(monkeypatch):
    from streamlit.testing.v1 import AppTest
    import ai.agent

    def sahte_chat(self, soru, gecmis):
        sql = "SELECT Bolge, SUM(Kar) AS Kar FROM sales GROUP BY 1"
        cfg = {"chart_type": "bar", "title": "Kâr", "x_column": "Bolge", "y_column": "yok"}
        return "cevap", self.data_provider.run_query(sql), cfg, sql

    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(ai.agent.BIAgent, "chat", sahte_chat)
    uygulama = AppTest.from_file("../app.py", default_timeout=30).run()
    uygulama.chat_input[0].set_value("kâr").run()
    uygulama.chat_input[0].set_value("tekrar").run()
    assert not uygulama.exception
    assert len(uygulama.warning) == 2
