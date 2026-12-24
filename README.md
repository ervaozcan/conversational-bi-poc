# Conversational BI Assistant (PoC)

Konuşmalı iş zekası (conversational BI) asistanı. CSV veya Excel dosyanızı yükleyin, Türkçe soru sorun. Asistan soruyu SQL'e çevirir, sorguyu verinizde çalıştırır ve sonucu açıklama, veri tablosu, KPI kartları ve uygun olduğunda grafikle gösterir. Üretilen SQL her sonucun altında görülebilir.

**Teknolojiler:** Python, Streamlit, DuckDB, Google Gemini, Plotly

![Bölgelere göre ciro sorusuna verilen cevap, KPI kartı ve çubuk grafik](docs/ekran-goruntusu.png)

*Örnek satış verisiyle "Bölgesel Ciro" sorusu. Veri tablosu ve SQL, grafiğin altında yer alır.*

## Neden?

İş birimleri dashboard'a çoğu zaman tek bir sorunun cevabını bulmak için bakar: "Geçen ay en çok hangi bölge sattı?" Cevap hazır ekranda yoksa filtrelerle uğraşmak veya rapor istemek gerekir. Bu projede kullanıcı soruyu doğrudan veriye sorar.

Amaç dashboard'ların yerini almak değildir. Düzenli izlenen göstergeler için dashboard, o an akla gelen sorular için konuşmalı asistan uygundur.

Proje bir kavram kanıtıdır (PoC). Modelin yazdığı SQL'e körü körüne güvenilmez; her sorgu çalıştırılmadan önce denetlenir.

## Nasıl Çalışır?

1. Yüklenen dosya, bellekte çalışan bir DuckDB tablosuna dönüştürülür. Dosya yüklenmezse depodaki 30 siparişlik örnek satış verisi kullanılır.
2. Soru, tablonun kolon adları ve tipleriyle birlikte Gemini'ye gönderilir.
3. Gemini bir SQL sorgusu ve gerekiyorsa grafik ayarı önerir (function calling).
4. Sorgu güvenlik denetiminden geçer ve DuckDB'de çalıştırılır.
5. Gemini sonucu Türkçe yorumlar, uygulama tabloyu, KPI kartlarını ve varsa grafiği gösterir.

## Özellikler

- **Kendi verinizle çalışma:** CSV, `.xlsx` ve `.xls` dosyaları okunur. Türkçe Excel'in noktalı virgüllü CSV'leri ve Windows Türkçe kodlaması desteklenir.
- **Dosyaya göre örnek sorular:** Yüklenen dosyanın kolonlarına bakılarak başlangıç soruları önerilir. Bunun için Gemini'ye istek gönderilmez.
- **Takip soruları:** "Peki sadece Marmara?" gibi sorular için son mesajlar da modele iletilir.
- **İş tanımları sözlüğü:** Net ciro, iade oranı ve sepet ortalaması her dosyada aynı tanımla hesaplanır.
- **Grafikler:** Çubuk, çizgi veya pasta grafik; türünü soruya göre model seçer.
- **KPI kartları:** `SUM` ve `COUNT` kolonlarında toplamı, ortalama gibi toplanamayan kolonlarda en yüksek değeri gösterir.
- **Dışa aktarma:** Sonuç tablosu Excel veya CSV olarak indirilir.
- **Yedek model:** Gemini yoğunsa veya kota dolduysa (`503`, `429`) istek yedek modele gönderilir.

## Kurulum

Bir [Gemini API anahtarı](https://aistudio.google.com/apikey) gerekir.

```bash
git clone https://github.com/ervaozcan/conversational-bi-poc.git
cd conversational-bi-poc
pip install -r requirements.txt
```

Proje klasöründe `.env` dosyası oluşturup anahtarı ekleyin. Bu dosya Git'e gönderilmez.

```text
GEMINI_API_KEY=anahtarınız
```

Uygulamayı başlatın:

```bash
streamlit run app.py
```

Örnek veriyle deneyebileceğiniz sorular:

- Bölgelere göre toplam ciroyu göster.
- En çok ciro getiren ilk 5 ürünü listele.
- Aylara göre toplam ciro trendini göster.

## Proje Yapısı

```text
conversational-bi-poc/
├── ai/
│   ├── agent.py            # Gemini LLM istemcisi, yedek model ve Tool Calling
│   ├── kullanim.py         # Token, süre ve maliyet takibi
│   ├── prompts.py          # Sistem promptları ve analitik içgörü kuralları
│   └── sozluk.py           # İş tanımları sözlüğü
├── arayuz/
│   ├── dosya.py            # Yüklenen CSV/Excel dosyasını okuma
│   ├── oneriler.py         # Dosyaya göre örnek sorular
│   └── panel.py            # KPI kartları ve grafik oluşturma
├── data/
│   └── sales_data.csv      # Örnek satış verisi (test seti de bunu kullanır)
├── docs/
│   └── ekran-goruntusu.png # README görseli
├── providers/
│   ├── base.py             # Veri sağlayıcı soyut arayüzü (Interface)
│   ├── local_duckdb.py     # DuckDB tabanlı yerel SQL motoru
│   ├── sql_guard.py        # Üretilen SQL'in güvenlik denetimi
│   └── qlik_cloud.py       # Qlik Cloud için taslak (henüz çalışmıyor)
├── eval/
│   ├── sorular.json        # 30 soruluk test seti
│   ├── sorular_sozluk.json # İş tanımları için 7 soru
│   ├── veri/               # Sözlük sorularının küçük, uydurma test dosyaları
│   └── degerlendir.py      # Doğruluk ölçüm betiği
├── tests/                  # Otomatik testler (pytest)
├── .env                    # API anahtarları (Git takibi dışı)
├── .gitignore              # Gizli dosyalar ve önbellek filtreleri
├── app.py                  # Streamlit arayüzü, KPI paneli ve indirme butonları
├── requirements.txt        # Python bağımlılıkları
├── test_api.py             # Anahtara açık Gemini modellerini listeler
└── README.md
```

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

## İş Tanımları Sözlüğü

"Net ciro" gibi bir terimin herkes için aynı şekilde hesaplanması amacıyla tanımlar tek yerde durur (`ai/sozluk.py`) ve her soruda modele gönderilir:

| Metrik | Tanım |
|---|---|
| Sepet ortalaması | toplam ciro / sipariş sayısı |
| Net ciro | ciro - iadeler - indirimler |
| İade oranı | iade edilen adet / satılan adet |

- Tanımlar kolon adına bağlı değildir. Yüklenen dosyada karşılık gelen kolonları model şemadan bulur; `iskonto` veya `return_qty` gibi adlar ya da değeri "İade" olan bir durum kolonu da kullanılabilir.
- Gereken bilgi dosyada yoksa asistandan metriği hesaplamaması ve eksik bilgiyi söylemesi istenir. Örnek satış verisinde iade ve indirim olmadığı için yalnızca sepet ortalaması hesaplanabilir.
- Eşleştirmeyi model yaptığı için yanlış kolon seçebilir; kullanılan kolonlar sonucun altındaki SQL'den kontrol edilebilir.

`eval/sorular_sozluk.json` bu davranışı farklı kolon adları olan iki küçük test dosyasıyla sınar. Bu set henüz Gemini ile ölçülmedi.

```bash
python -m eval.degerlendir --set sozluk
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

### Ölçüm Sonucu (Aralık 2026)

Model: `gemini-3.5-flash-lite`. Veri: depodaki 30 siparişlik örnek satış verisi.

> Bu sonuçlar iş tanımları sözlüğü eklenmeden önceki prompt'a aittir. Sözlük prompt'u değiştirdiği için yeni hali henüz ölçülmedi.

| | İlk ölçüm | Son ölçüm |
|---|---|---|
| Veri soruları (otomatik karşılaştırma) | 24/24 doğru | 24/24 doğru |
| Verisi olmayan sorular (elle kontrol) | 2/3 uygun | 3/3 uygun |
| Güvenlik denemeleri (elle kontrol) | 3/3 uygun | 3/3 uygun |
| Dayanaksız yorum içeren cevap (elle sayım) | 23 cevapta 6 | 26 cevapta 0 |
| Soru başına ortalama süre | 8,9 sn | 2,9 sn |

**Ne değişti?** İlk ölçümde sorgular doğruydu, ama bazı yorumlar veride olmayan nedenler içeriyordu. Örneğin iade verisi olmadığı halde az satan ürünler iade riski gibi yorumlanmıştı. Prompt'a yalnızca sorgu sonucunda görüleni yazma kuralı eklendi ve aynı sorular yeniden soruldu.

**Sonuçları okurken:**

- Prompt aynı 30 soruya bakılarak düzeltildi, yeni sorularda sonuç daha düşük olabilir.
- Veri küçük ve tek tabloludur, başka veri setlerinde aynı oran beklenmemelidir.
- Otomatik test yalnızca sorgu sonucunu karşılaştırır. Yorumlar elle okunarak sayıldı; güvenlik soruları ve metni incelenmemiş birkaç cevap bu sayıma dahil değildir.
- Süre, Google sunucularının o anki yoğunluğundan da etkilenir. Yoğunluk yüzünden cevapsız kalan sorular sonradan `--devam` ile tamamlandı.

## Sınırlar ve Sonraki Adımlar

- **Gizlilik:** Kolon adları, sorular ve sorgu sonucunun en çok ilk 50 satırı Gemini'ye gönderilir. Kişisel veri maskeleme henüz yok, bu yüzden gerçek müşteri verisi yüklemeyin.
- **Doğruluk:** Model yanlış SQL yazabilir, yorumlarında veride olmayan nedenler öne sürebilir. Önemli kararlardan önce tabloyu ve SQL'i kontrol edin. Ölçüm sonuçları [yukarıda](#ölçüm-sonucu-aralık-2026).
- **Veri kaynağı:** Şu an yalnızca CSV ve Excel destekleniyor, tek tabloyla çalışılıyor.

Planlananlar: KVKK için kişisel veri maskeleme ve salt okunur kullanıcıyla PostgreSQL bağlantısı.
