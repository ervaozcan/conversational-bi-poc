import tempfile
import threading
from pathlib import Path

import duckdb
import pandas as pd

from providers.base import BaseDataProvider
from providers.sql_guard import GuvensizSorguHatasi, sorguyu_dogrula


class LocalDuckDBProvider(BaseDataProvider):
    MAKS_SATIR = 10_000
    ZAMAN_ASIMI_SN = 10

    def __init__(self, csv_path: str):
        self.csv_path = csv_path
        self.conn = duckdb.connect(database=':memory:')
        guvenli_yol = csv_path.replace("'", "''")
        self.conn.execute(f"CREATE TABLE sales AS SELECT * FROM read_csv_auto('{guvenli_yol}')")
        self._kilitle()

    @classmethod
    def tablodan(cls, df: pd.DataFrame) -> "LocalDuckDBProvider":
        """Kullanıcının yüklediği tabloyu yükler. Her çağrı kendi geçici klasörünü kullanır
        ve klasör hemen silinir; böylece kullanıcılar birbirinin verisini göremez."""
        with tempfile.TemporaryDirectory() as klasor:
            yol = Path(klasor) / "veri.csv"
            df.to_csv(yol, index=False)  # kolon tiplerini (ör. tarih) DuckDB CSV'den tanır
            return cls(str(yol))

    def _kilitle(self):
        """Veri yüklendikten sonra çağrılır; sıralama önemlidir."""
        self.conn.execute("SET python_enable_replacements = false")  # Python değişkenleri okunamasın
        self.conn.execute("SET enable_external_access = false")      # dosya ve ağ erişimi kapansın
        self.conn.execute("SET lock_configuration = true")           # ayarlar geri açılamasın

    def run_query(self, sql_query: str) -> pd.DataFrame:
        sorguyu_dogrula(self.conn, sql_query)

        # "WITH x AS (DELETE ...) SELECT ..." de SELECT sayılır; salt okunur işlem yazmayı motorda engeller
        self.conn.execute("BEGIN TRANSACTION READ ONLY")
        zamanlayici = threading.Timer(self.ZAMAN_ASIMI_SN, self.conn.interrupt)
        zamanlayici.start()
        try:
            # Tamamı yerine en çok 5 blok (5 x 2048 satır) çekilir; sınır aşımını görmeye yeter
            df = self.conn.execute(sql_query).fetch_df_chunk(5)
        except duckdb.InterruptException:
            raise GuvensizSorguHatasi(f"Sorgu {self.ZAMAN_ASIMI_SN} saniyede bitmediği için durduruldu.") from None
        finally:
            zamanlayici.cancel()
            self.conn.execute("ROLLBACK")

        if len(df) > self.MAKS_SATIR:
            raise GuvensizSorguHatasi(
                f"Sonuç {self.MAKS_SATIR} satırdan fazla. Sorguyu toplulaştırın veya LIMIT ekleyin."
            )
        return df

    def get_schema(self) -> str:
        schema_info = self.conn.execute("DESCRIBE sales").fetchall()
        schema_str = "Tablo Adı: sales\nSütunlar:\n"
        for col in schema_info:
            schema_str += f"- {col[0]} ({col[1]})\n"
        return schema_str
