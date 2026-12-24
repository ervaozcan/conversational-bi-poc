import pytest
from google.genai import types

from ai.agent import BIAgent
from ai.prompts import SYSTEM_PROMPT_TEMPLATE
from providers.local_duckdb import LocalDuckDBProvider


def yanit(*parcalar):
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=list(parcalar)))]
    )


def sql_cagrisi(sql):
    return yanit(types.Part.from_function_call(name="execute_sql", args={"sql_query": sql}))


@pytest.fixture
def ajan(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    return BIAgent(LocalDuckDBProvider("data/sales_data.csv"))


def yanitla(monkeypatch, ajan, uret):
    """Gemini yerine uret(istek_no) cevabını döndürür; yapılan istekleri listeler."""
    istekler = []

    def sahte(**kwargs):
        istekler.append(kwargs)
        return uret(len(istekler))

    monkeypatch.setattr(ajan.client.models, "generate_content", sahte)
    return istekler


def test_surekli_arac_cagiran_model_durdurulur(monkeypatch, ajan):
    istekler = yanitla(monkeypatch, ajan, lambda no: sql_cagrisi("SELECT COUNT(*) FROM sales"))
    metin, df, grafik, sql = ajan.chat("soru", [])
    assert len(istekler) == ajan.MAKS_ARAC_TURU + 1
    assert "cevaplayamadım" in metin
    assert df is None and grafik is None  # yarım sonuç cevap gibi gösterilmez
    assert sql == "SELECT COUNT(*) FROM sales"


def test_sinira_kadar_hatali_sql_duzeltilebilir(monkeypatch, ajan):
    def uret(no):
        if no < ajan.MAKS_ARAC_TURU:
            return sql_cagrisi("SELECT Olmayan_Sutun FROM sales")
        if no == ajan.MAKS_ARAC_TURU:
            return sql_cagrisi("SELECT COUNT(*) FROM sales")
        return yanit(types.Part.from_text(text="30 sipariş var."))

    yanitla(monkeypatch, ajan, uret)
    metin, df, _, _ = ajan.chat("soru", [])
    assert metin == "30 sipariş var." and df.iloc[0, 0] == 30


def test_prompt_semayla_doldurulur(ajan):
    prompt = SYSTEM_PROMPT_TEMPLATE.format(db_schema=ajan.data_provider.get_schema(), sozluk="")
    assert "Toplam_Ciro" in prompt and "Veriye Bağlılık" in prompt
