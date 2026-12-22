"""LLM'in ürettiği SQL'i çalıştırmadan önce denetler.

Kelime aramak yerine (ör. "DROP geçiyor mu?") DuckDB'nin kendi ayrıştırıcısı kullanılır.
Böylece içinde "drop" geçen masum bir metin filtresi engellenmez,
yorum satırı veya büyük/küçük harf hilesi de denetimi aşamaz.
"""
import duckdb


class GuvensizSorguHatasi(ValueError):
    """Sorgu güvenlik kurallarına uymadığında fırlatılır."""


def sorguyu_dogrula(conn: duckdb.DuckDBPyConnection, sql: str) -> str:
    if not sql or not sql.strip():
        raise GuvensizSorguHatasi("Boş sorgu çalıştırılamaz.")

    ifadeler = conn.extract_statements(sql)  # SQL bozuksa ParserException fırlatır

    if len(ifadeler) != 1:
        raise GuvensizSorguHatasi("Tek seferde yalnızca bir sorgu çalıştırılabilir.")
    if ifadeler[0].type != duckdb.StatementType.SELECT:
        raise GuvensizSorguHatasi("Yalnızca SELECT sorgularına izin verilir.")
    return sql
