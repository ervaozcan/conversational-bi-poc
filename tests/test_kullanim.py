from datetime import date

import pandas as pd
import pytest
from google.genai import types
from google.genai.errors import APIError

from ai.agent import BIAgent
from ai.kullanim import Kullanim, maliyet_hesapla
from eval.degerlendir import kullanim_ozeti, soruyu_calistir
from providers.local_duckdb import LocalDuckDBProvider

SQL = "SELECT SUM(Toplam_Ciro) FROM sales"


def cevap(sql=None, **token):
    """Gemini'nin gerçek cevap tipi; sql verilirse araç çağrısı, yoksa metin döner."""
    parca = types.Part.from_function_call(name="execute_sql", args={"sql_query": sql}) if sql \
        else types.Part.from_text(text="cevap")
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=[parca]))],
        usage_metadata=types.GenerateContentResponseUsageMetadata(**token) if token else None,
    )


@pytest.fixture
def ajan(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    return BIAgent(LocalDuckDBProvider("data/sales_data.csv"))


def sirayla(monkeypatch, ajan, yanitlar):
    """Her Gemini isteğinde sıradaki yanıtı verir; istek gerçekte gönderilmez."""
    kalan = iter(yanitlar)

    def uret(**_):
        yanit = next(kalan)
        if isinstance(yanit, Exception):
            raise yanit
        return yanit

    monkeypatch.setattr(ajan.client.models, "generate_content", uret)


@pytest.mark.parametrize("gun, beklenen", [
    (date(2026, 12, 31), 0.75 * 0.8 + 0.075 * 0.2 + 3.75 * 0.3),
    (date(2027, 1, 1), 1.50 * 0.8 + 0.15 * 0.2 + 7.50 * 0.3),
])
def test_maliyet_tarihe_onbellege_ve_dusunmeye_gore(gun, beklenen):
    tutar = maliyet_hesapla("gemini-3.8-flash", 1_000_000, 200_000, 100_000, 200_000, gun)
    assert tutar == pytest.approx(beklenen)


def test_flash_lite_fiyati():
    tutar = maliyet_hesapla("gemini-3.5-flash-lite", 1_000_000, 200_000, 100_000, 200_000)
    assert tutar == pytest.approx(0.30 * 0.8 + 0.03 * 0.2 + 2.50 * 0.3)


def test_uygulamadaki_her_modelin_fiyati_var():
    for model in BIAgent.models:
        assert maliyet_hesapla(model, 1, 0, 1, 0) > 0
    assert maliyet_hesapla("bilinmeyen-model", 1, 0, 1, 0) is None


def test_bir_sorudaki_tum_istekler_toplanir(monkeypatch, ajan):
    ilk = cevap(SQL, prompt_token_count=1000, candidates_token_count=50, thoughts_token_count=200)
    son = cevap(prompt_token_count=1300, candidates_token_count=300)
    sirayla(monkeypatch, ajan, [ilk, son, son])
    ajan.chat("soru", [])
    k = ajan.kullanim
    assert (k.istek, k.girdi, k.cikti, k.dusunme, k.token) == (2, 2300, 350, 200, 2850)
    assert k.maliyet_usd == pytest.approx(maliyet_hesapla(ajan.models[0], 2300, 0, 350, 200))
    ajan.chat("soru", [])
    assert ajan.kullanim.istek == 1  # her soruda sıfırdan başlar


def test_yarida_kalan_sorunun_tokeni_kaybolmaz(monkeypatch, ajan):
    kota = APIError(429, {"error": {"message": "kota", "status": "RESOURCE_EXHAUSTED"}})
    sirayla(monkeypatch, ajan, [cevap(SQL, prompt_token_count=1000)] + [kota] * len(ajan.models))
    with pytest.raises(APIError):
        ajan.chat("soru", [])
    assert (ajan.kullanim.istek, ajan.kullanim.girdi) == (1, 1000)


def test_token_bilgisi_gelmezse_cevap_bozulmaz_maliyet_bilinmez(monkeypatch, ajan):
    sirayla(monkeypatch, ajan, [cevap()])
    assert ajan.chat("soru", [])[0] == "cevap"
    assert ajan.kullanim.maliyet_usd is None
    assert "maliyet bilinmiyor" in (Kullanim() + ajan.kullanim).ozet()


def test_ozet_metni():
    assert Kullanim(istek=2, girdi=2300, cikti=350, maliyet_usd=0.00304).ozet() == "2 istek · 2.650 token · ~0.0030 USD"


def test_olcum_kullanimi_kaydeder(monkeypatch, ajan):
    sirayla(monkeypatch, ajan, [cevap(SQL, prompt_token_count=1000), cevap(prompt_token_count=1200)])
    soru = {"id": 1, "tur": "veri", "soru": "Toplam ciro?", "referans_sql": SQL}
    kayit = soruyu_calistir(ajan, ajan.data_provider, soru)
    assert (kayit["sonuc"], kayit["istek"], kayit["girdi"]) == ("DOĞRU", 2, 2200)


def test_olcum_ozeti_kaydi_olmayan_satirlari_katmaz():
    # --devam sonrası boş hücreler "" gelir; bu özellikten önceki satırlarda kolon hiç yoktur
    df = pd.DataFrame([
        {"sure_sn": 4, "istek": 2, "girdi": 1000, "onbellek": 0, "cikti": 100, "dusunme": 0},
        {"sure_sn": 9, "istek": "", "girdi": "", "onbellek": "", "cikti": "", "dusunme": ""},
        {"sure_sn": 9},
    ])
    ozet = kullanim_ozeti(df, "gemini-3.8-flash")
    assert "(1 soru): 4.0 sn, 2.0 istek, 1000 girdi" in ozet
    assert kullanim_ozeti(df[["sure_sn"]], "gemini-3.8-flash") == ""


def test_arayuz_cevap_altinda_ve_sol_menude_gosterir(monkeypatch):
    from streamlit.testing.v1 import AppTest

    def sahte_chat(self, soru, gecmis):
        assert all(set(m) == {"role", "content"} for m in gecmis)  # kullanım bilgisi modele gitmez
        self.kullanim = Kullanim(istek=2, girdi=1500, maliyet_usd=0.001)
        if soru == "hata":
            raise RuntimeError("503 UNAVAILABLE")
        return "cevap", None, None, None

    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(BIAgent, "chat", sahte_chat)
    uygulama = AppTest.from_file("../app.py", default_timeout=30).run()
    for soru in ("ilk", "ikinci", "hata"):
        uygulama.chat_input[0].set_value(soru).run()
    assert not uygulama.exception
    assert sum("2 istek · 1.500 token" in c.value for c in uygulama.caption) == 2
    assert any("6 istek · 4.500 token · ~0.0030 USD" in m.value for m in uygulama.sidebar.markdown)
