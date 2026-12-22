import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from ai.agent import BIAgent
from arayuz.oneriler import ornek_sorular
from providers.local_duckdb import LocalDuckDBProvider

IK = pd.DataFrame({
    "Personel_ID": [1, 2, 3, 4],
    "Ad_Soyad": ["A", "B", "C", "D"],
    "Departman": ["Satış", "Satış", "İK", "İK"],
    "Giris_Tarihi": ["2025-01-05", "2025-02-05", "2025-02-06", "2025-03-01"],
    "Yas": [25, 30, 35, 40],
})


def sorular(df):
    veri = LocalDuckDBProvider.tablodan(df).run_query("SELECT * FROM sales LIMIT 10000")
    return [soru for _, soru in ornek_sorular(veri)]


def test_sorular_dosyanin_kolonlarindan_uretilir():
    assert sorular(IK) == [
        "Departman kolonuna göre kayıt sayısını bar chart olarak göster.",
        "Departman kolonuna göre ortalama Yas değerini bar chart olarak göster.",
        "Giris_Tarihi kolonuna göre aylık kayıt sayısını line chart olarak göster.",
    ]


def test_uygun_kolon_yoksa_genel_soru_onerilir():
    assert sorular(IK[["Personel_ID", "Ad_Soyad"]]) == ["Toplam kaç kayıt var?"]
    assert sorular(IK[["Yas"]]) == ["Yas değeri en yüksek 5 kaydı listele.", "Toplam kaç kayıt var?"]


@pytest.fixture
def uygulama(monkeypatch):
    """Gerçek uygulama, sahte cevapla: sorulan soru uygulama.sorulan listesine yazılır."""
    sorulan = []

    def sahte_chat(self, soru, gecmis):
        sorulan.append(soru)
        sql = "SELECT COUNT(*) AS Kayit FROM sales" + (" HAVING false" if soru == "boş" else "")
        return "cevap", self.data_provider.run_query(sql), None, sql

    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(BIAgent, "chat", sahte_chat)
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    at.sorulan = sorulan
    return at


def test_grafik_yoksa_da_tablo_ve_sql_gosterilir(uygulama):
    uygulama.chat_input[0].set_value("Kaç kayıt var?").run()
    assert not uygulama.exception and not uygulama.warning
    assert uygulama.dataframe[0].value["Kayit"].tolist() == [30]
    assert "SELECT COUNT(*)" in uygulama.code[0].value
    assert any("### Kaç kayıt var?" in m.value for m in uygulama.markdown)


def test_bos_sonuc_belirtilir(uygulama):
    uygulama.chat_input[0].set_value("boş").run()
    assert not uygulama.exception
    assert any("kayıt bulunamadı" in i.value for i in uygulama.info)


def test_yuklenen_dosyada_dugmeler_degisir(uygulama):
    assert uygulama.button(key="ornek_0").label == "📍 Bölgesel Ciro"
    uygulama.file_uploader[0].set_value(("ik.csv", IK.to_csv(index=False).encode(), "text/csv")).run()
    assert not uygulama.exception
    uygulama.button(key="ornek_0").click().run()
    assert uygulama.sorulan == ["Departman kolonuna göre kayıt sayısını bar chart olarak göster."]
