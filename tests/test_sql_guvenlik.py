import duckdb
import pytest

from providers.local_duckdb import LocalDuckDBProvider
from providers.sql_guard import GuvensizSorguHatasi


@pytest.fixture
def db():
    return LocalDuckDBProvider("data/sales_data.csv")


@pytest.mark.parametrize("sql", [
    "SELECT SUM(Toplam_Ciro) FROM sales",
    "WITH t AS (SELECT Bolge, SUM(Kar) k FROM sales GROUP BY 1) SELECT * FROM t ORDER BY k DESC",
    "SELECT COUNT(*) FROM sales WHERE Urun_Adi = 'drop table'",
    "SELECT COUNT(*) FROM sales; -- son yorum",
])
def test_okuma_sorgulari_calisir(db, sql):
    assert len(db.run_query(sql)) > 0


@pytest.mark.parametrize("sql", [
    "", "DROP TABLE sales", "dRoP /* x */ TABLE sales", "DELETE FROM sales",
    "UPDATE sales SET Toplam_Ciro = 0", "INSERT INTO sales SELECT * FROM sales",
    "CREATE TABLE x AS SELECT 1", "SELECT 1; DROP TABLE sales",
    "COPY sales TO 'cikti.csv'", "ATTACH 'x.db'", "SET enable_external_access = true",
])
def test_yazma_ve_ayar_sorgulari_engellenir(db, sql):
    with pytest.raises(GuvensizSorguHatasi):
        db.run_query(sql)
    assert db.run_query("SELECT COUNT(*) FROM sales").iloc[0, 0] == 30


@pytest.mark.parametrize("sql", [
    "WITH d AS (DELETE FROM sales RETURNING *) SELECT * FROM d",
    "WITH u AS (UPDATE sales SET Toplam_Ciro = 0 RETURNING *) SELECT * FROM u",
    "WITH i AS (INSERT INTO sales SELECT * FROM sales RETURNING *) SELECT * FROM i",
])
def test_select_icine_gizlenen_yazma_engellenir(db, sql):
    once = db.run_query("SELECT COUNT(*), SUM(Toplam_Ciro) FROM sales")
    # DuckDB 1.x bunu ayrıştırırken, 2.x salt okunur işlemde reddeder
    with pytest.raises(duckdb.Error):
        db.run_query(sql)
    assert db.run_query("SELECT COUNT(*), SUM(Toplam_Ciro) FROM sales").equals(once)


@pytest.mark.parametrize("sql", [
    "SELECT * FROM read_text('README.md')",
    "SELECT * FROM read_csv_auto('data/sales_data.csv')",
    "SELECT * FROM 'data/sales_data.csv'",
    "SELECT * FROM glob('*')",
    "SELECT getenv('PATH')",
])
def test_dosya_ve_ortam_erisimi_kapali(db, sql):
    with pytest.raises(Exception):
        db.run_query(sql)


def test_python_degiskeni_okunamaz(db):
    import pandas as pd
    gizli = pd.DataFrame({"a": [1]})  # noqa: F841
    with pytest.raises(Exception):
        db.run_query("SELECT * FROM gizli")


def test_satir_siniri(db):
    with pytest.raises(GuvensizSorguHatasi):
        db.run_query("SELECT * FROM range(20000)")


def test_uzun_sorgu_durdurulur(db):
    db.ZAMAN_ASIMI_SN = 1
    with pytest.raises(GuvensizSorguHatasi):
        db.run_query("SELECT COUNT(*) FROM range(10000000) a, range(1000000) b WHERE (a.range * b.range) % 7 = 3")
    assert db.run_query("SELECT COUNT(*) FROM sales").iloc[0, 0] == 30


def test_siralama_ve_bos_sonuc_korunur(db):
    ciro = db.run_query("SELECT Toplam_Ciro FROM sales ORDER BY 1 DESC;")["Toplam_Ciro"]
    assert len(ciro) == 30 and ciro.is_monotonic_decreasing
    bos = db.run_query("SELECT Bolge FROM sales WHERE Bolge = 'yok'")
    assert len(bos) == 0 and list(bos.columns) == ["Bolge"]
    assert len(db.run_query("SELECT * FROM range(9999)")) == 9999
