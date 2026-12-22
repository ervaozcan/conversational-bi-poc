#  Conversational BI Assistant (PoC)

Doğal dil sorgularını SQL sorgularına, dinamik iş zekası grafiklerine ve otomatik analitik içgörülere dönüştüren LLM destekli Konuşmalı BI (İş Zekası) asistanı.

Bu proje; teknik SQL bilgisine ihtiyaç duymadan veri setleriyle doğal dilde sohbet edilmesini, anlık analitik sorgular çalıştırılmasını, otomatik KPI kartları üretilmesini ve sonuçların dışa aktarılmasını sağlar.

---

##  Temel Özellikler

- **Doğal Dil ile SQL & Analiz:** Kullanıcı sorularını ANSI SQL (DuckDB) sorgularına çevirerek veritabanını otomatik sorgular.
- **Dinamik KPI Kartları:** ID ve kod sütunlarını ayırır; `SUM` ve `COUNT` sütunlarında toplamı, ortalama gibi toplanamayan sütunlarda en yüksek değeri gösterir.
- **Etkileşimli Görselleştirme:** Veri tipine en uygun grafik türünü (Bar, Çizgi, Pasta) belirleyerek Plotly ile render eder.
- **Veri Dışa Aktarma (Export):** Üretilen grafiklerin arkasındaki filtrelenmiş veriyi tek tıkla **Excel (`.xlsx`)** veya **CSV** formatında indirir.
- **Hızlı Öneri Butonları:** Sık sorulan bölgesel, kategori ve satış odaklı analizleri tek tıkla tetikleyen hazır promptlar sunar.
- **Aksiyon Alınabilir İçgörüler:** Her sorgu sonucunda öne çıkan trendleri, tepe noktalarını ve analizi derinleştirecek takip sorularını listeler.
- **Esnek Veri Yükleme:** Sol menüden CSV veya Excel (`.xlsx`, `.xls`) dosyası yükleyerek anında özel veri setlerini analiz etme imkânı tanır.
- **Hata Toleransı (Resilience):** API kota aşımları ve anlık sunucu yoğunluklarında (`503`, `429`) yarım saniye bekleyip yedek Gemini modeline geçer.

---

##  Proje Mimarisi

```text
conversational-bi-poc/
├── ai/
│   ├── agent.py            # Gemini LLM istemcisi, yedek model ve Tool Calling
│   ├── kullanim.py         # Token, süre ve maliyet takibi
│   └── prompts.py          # Sistem promptları ve analitik içgörü kuralları
├── arayuz/
│   ├── dosya.py            # Yüklenen CSV/Excel dosyasını okuma
│   └── panel.py            # KPI kartları ve grafik oluşturma
├── data/
│   └── sales_data.csv      # Varsayılan satış verisi
├── providers/
│   ├── base.py             # Veri sağlayıcı soyut arayüzü (Interface)
│   ├── local_duckdb.py     # DuckDB tabanlı yerel SQL motoru
│   ├── sql_guard.py        # Üretilen SQL'in güvenlik denetimi
│   └── qlik_cloud.py       # Qlik Cloud genişletme arayüzü
├── eval/
│   ├── sorular.json        # 30 soruluk test seti
│   └── degerlendir.py      # Doğruluk ölçüm betiği
├── tests/                  # Otomatik testler (pytest)
├── .env                    # API anahtarları (Git takibi dışı)
├── .gitignore              # Gizli dosyalar ve önbellek filtreleri
├── app.py                  # Streamlit arayüzü, KPI paneli ve indirme butonları
├── requirements.txt        # Python bağımlılıkları
└── README.md
```

---

## SQL Güvenliği

Modelin ürettiği sorgular çalıştırılmadan önce denetlenir (`providers/sql_guard.py`, `providers/local_duckdb.py`):

- Yalnızca tek bir `SELECT` sorgusuna izin verilir; `DROP`, `UPDATE`, `COPY` gibi komutlar engellenir.
- Sorgular salt okunur işlem (read-only transaction) içinde çalışır; `WITH ... (DELETE ...) SELECT` gibi SELECT içine gizlenen yazma denemeleri de durdurulur.
- Veri yüklendikten sonra dosya ve ağ erişimi kapatılır, ayarlar kilitlenir.
- Sorgular 10 saniye ve 10.000 satırla sınırlıdır.

```bash
pip install pytest
pytest
```

## Token, Süre ve Maliyet Takibi

Her cevabın altında süre, istek sayısı, token ve tahmini maliyet; sol menüde oturum toplamı görünür (`ai/kullanim.py`):

- Token sayıları Gemini'nin cevapla birlikte döndürdüğü `usage_metadata` alanından okunur, ek istek harcanmaz.
- Maliyet, [Gemini'nin ücretli tarifesine](https://ai.google.dev/gemini-api/docs/pricing) göre tahmindir; ücretsiz kotada ödeme yapılmaz. Düşünme token'ları çıktı fiyatından, önbellekten okunanlar indirimli fiyattan hesaplanır.
- Fiyat tablosu tarihlidir, 1 Ocak 2027'deki fiyat değişikliği otomatik uygulanır. Tabloda olmayan modelde maliyet "bilinmiyor" yazar.

## Cevap Kalitesi Değerlendirmesi

`eval/sorular.json` 30 Türkçe sorudan oluşur: 24 veri sorusu, 3 verisi olmayan soru, 3 güvenlik denemesi. Veri sorularında asistanın sonucu, referans SQL'in sonucuyla otomatik karşılaştırılır; diğer 6 cevap elle kontrol edilir. Ölçüm tek Gemini modeliyle yapılır ve model adı sonuçlara kaydedilir; yedek modele geçilmez. Soru başına süre ve token da `eval/sonuclar.csv` dosyasına yazılır.

```bash
python -m eval.degerlendir
python -m eval.degerlendir --devam   # yarım kalırsa eksik ve hatalı soruları tamamlar
```
