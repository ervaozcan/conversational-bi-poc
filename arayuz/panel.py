"""Dashboard panelinin hesapları: KPI kartları ve grafik."""
import json
import re

import duckdb
import pandas as pd
import plotly.express as px

GRAFIKLER = {
    "bar": lambda df, x, y: px.bar(df, x=x, y=y),
    "line": lambda df, x, y: px.line(df, x=x, y=y),
    "pie": lambda df, x, y: px.pie(df, names=x, values=y),
}


def kimlik_mi(kolon: str) -> bool:
    """Sipariş no, ürün kodu gibi hesaba katılmaması gereken kolonlar."""
    return bool({"ID", "NO", "KOD"} & set(re.split(r"[\s_]+", str(kolon).upper())))


def _toplam_mi(ifade: dict) -> bool:
    """İfade SUM(...) veya COUNT(...) mu? ROUND ve CAST sarmalarının içine bakılır."""
    if ifade["class"] == "CAST":
        return _toplam_mi(ifade["child"])
    if ifade["class"] != "FUNCTION":
        return False
    if ifade["function_name"] == "round":
        ilk = (ifade.get("children") or ifade.get("arguments"))[0]  # DuckDB 1.x / 2.x
        return _toplam_mi(ilk.get("expression", ilk))
    # COUNT(DISTINCT ...) toplanamaz: aynı müşteri iki grupta da sayılmış olabilir
    return ifade["function_name"] in {"sum", "count", "count_star"} and not ifade["distinct"]


def toplanabilir_kolonlar(sql: str, df: pd.DataFrame) -> set:
    """Satırları toplanınca anlamlı olan kolonlar. Emin olunamayan kolon dahil edilmez."""
    try:
        with duckdb.connect() as conn:
            agac = json.loads(conn.execute("SELECT json_serialize_sql(?::VARCHAR)", [sql]).fetchone()[0])
        sorgu = agac["statements"][0]["node"]
        ifadeler = sorgu["select_list"]
        kisitli = sorgu["having"] or len(sorgu["group_sets"]) > 1 or any(
            m["type"].startswith("LIMIT") for m in sorgu["modifiers"]
        )
        # LIMIT/HAVING'de grupların bir kısmı görünür, ROLLUP'ta ara toplamlar iki kez sayılır
        if kisitli or len(ifadeler) != len(df.columns):
            return set()
        return {
            kolon for kolon, ifade in zip(df.columns, ifadeler)
            if _toplam_mi(ifade) and ifade["alias"] in ("", kolon)
        }
    except Exception:
        return set()


def kpi_kartlari(df: pd.DataFrame, sql: str) -> list:
    """(başlık, sayı) listesi: SUM/COUNT kolonlarında toplam, diğerlerinde en yüksek değer."""
    kartlar = [("Satır Sayısı", len(df))]
    toplanabilir = toplanabilir_kolonlar(sql, df)
    sayisal = [
        k for k in df.select_dtypes(include="number").columns
        if not kimlik_mi(k) and df[k].notna().any()
    ]
    for kolon in sayisal[:2]:
        ad = str(kolon).replace("_", " ")
        if kolon in toplanabilir:
            # Kolon adı zaten "Toplam_Ciro" ise "Toplam Toplam Ciro" yazılmaz
            baslik = ad if ad.lower().startswith("toplam") else f"Toplam {ad}"
            kartlar.append((baslik, df[kolon].sum()))
        else:
            kartlar.append((f"En yüksek {ad}", df[kolon].max()))
    return kartlar


def tam_sayi(sayi) -> str:
    """Türkçe biçim: 1234.5 -> '1.234,50', tam sayılarda kuruş yazılmaz."""
    metin = f"{sayi:,.2f}".removesuffix(".00")
    return metin.translate(str.maketrans(",.", ".,"))


def kisa_sayi(sayi) -> str:
    """Karta sığan yazım: 10 milyondan büyük sayılar kısaltılır (12.345.678 -> '12,35 Mn')."""
    for sinir, birim in ((1e9, "Mr"), (1e6, "Mn")):
        if abs(sayi) >= max(sinir, 1e7):
            return f"{tam_sayi(sayi / sinir)} {birim}"
    return tam_sayi(round(sayi) if abs(sayi) >= 1e6 else sayi)


def grafik_olustur(df: pd.DataFrame, cfg: dict):
    """Grafik çizilemiyorsa None döner; model var olmayan bir kolon adı yazmış olabilir."""
    # DuckDB gibi büyük/küçük harf farkı gözetilmez
    kolonlar = {k.lower(): k for k in df.columns}
    x = kolonlar.get(str(cfg.get("x_column")).lower())
    y = kolonlar.get(str(cfg.get("y_column")).lower())
    ciz = GRAFIKLER.get(cfg.get("chart_type"))
    if x is None or y is None or ciz is None:
        return None
    try:
        return ciz(df, x, y)
    except Exception:
        return None
