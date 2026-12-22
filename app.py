import io
import time
import streamlit as st
import pandas as pd
from dotenv import load_dotenv
from providers.local_duckdb import LocalDuckDBProvider
from ai.agent import BIAgent
from ai.kullanim import Kullanim
from arayuz.dosya import DosyaOkunamadi, dosya_oku
from arayuz.oneriler import SATIS_SORULARI, ornek_sorular
from arayuz.panel import grafik_olustur, kisa_sayi, kpi_kartlari, tam_sayi

load_dotenv(override=True)

st.set_page_config(page_title="Conversational BI Dashboard", layout="wide")
st.title("📊 Conversational BI Assistant")

# --- SOL MENÜ: DOSYA YÜKLEME VE YÖNETİM ---
st.sidebar.header("📁 Veri Kaynağı")
uploaded_file = st.sidebar.file_uploader(
    "CSV veya Excel dosyası yükleyin", 
    type=["csv", "xlsx", "xls"]
)

# Streamlit her yüklemeye ayrı kimlik verir; aynı adlı güncel dosya da böylece yeniden okunur
veri_kimligi = uploaded_file.file_id if uploaded_file is not None else "ornek"

st.sidebar.markdown("---")
if st.sidebar.button("🗑️ Sohbeti ve Paneli Sıfırla", use_container_width=True):
    st.session_state.messages = []
    st.session_state.charts_history = []
    st.rerun()

# --- VERİ KÜMESİ BAŞLATMA ---
if st.session_state.get("veri_kimligi") != veri_kimligi:
    if uploaded_file is None:
        provider = LocalDuckDBProvider("data/sales_data.csv")
        sorular = SATIS_SORULARI
    else:
        try:
            provider = LocalDuckDBProvider.tablodan(dosya_oku(uploaded_file.name, uploaded_file.getvalue()))
        except DosyaOkunamadi as e:
            st.error(str(e))
            st.stop()
        sorular = ornek_sorular(provider.run_query("SELECT * FROM sales LIMIT 10000"))
    st.session_state.provider = provider
    st.session_state.agent = BIAgent(provider)
    st.session_state.ornek_sorular = sorular
    st.session_state.messages = []
    st.session_state.charts_history = []
    st.session_state.veri_kimligi = veri_kimligi

if uploaded_file is not None:
    st.sidebar.success(f"✅ Yüklendi: {uploaded_file.name}")

# Sohbet sıfırlansa da harcanan token geri gelmez; bu yüzden toplam ayrı tutulur
if "toplam_kullanim" not in st.session_state:
    st.session_state.toplam_kullanim = Kullanim()
kullanim_alani = st.sidebar.empty()  # soru cevaplandıktan sonra, en altta doldurulur

# --- ARAYÜZ DÜZENİ ---
left_col, right_col = st.columns([1, 1])

with left_col:
    st.subheader("💬 Asistan ile Sohbet")
    
    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.write(msg["content"])
            if "kullanim" in msg:
                st.caption(msg["kullanim"])

    st.markdown("💡 **Örnek Başlangıç Soruları:**")
    prompt_cols = st.columns(3)
    quick_prompt = None

    for i, (etiket, soru) in enumerate(st.session_state.ornek_sorular):
        if prompt_cols[i].button(etiket, help=soru, use_container_width=True, key=f"ornek_{i}"):
            quick_prompt = soru

    typed_input = st.chat_input("Verilerinizle ilgili bir soru veya takip sorusu sorun...")
    user_input = quick_prompt if quick_prompt else typed_input
    
    if user_input:
        st.session_state.messages.append({"role": "user", "content": user_input})
        with st.chat_message("user"):
            st.write(user_input)

        with st.chat_message("assistant"):
            with st.spinner("Veri analiz ediliyor..."):
                try:
                    # Hız için modele yalnızca son 4 mesaj gönderilir
                    api_history = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages[-5:-1]]
                    basla = time.perf_counter()
                    try:
                        response_text, df, chart_config, sql_query = st.session_state.agent.chat(user_input, api_history)
                    finally:
                        # Yarıda kalan soru da token harcamış olabilir
                        st.session_state.toplam_kullanim += st.session_state.agent.kullanim
                    kullanim = f"{time.perf_counter() - basla:.1f} sn · {st.session_state.agent.kullanim.ozet()}"
                    
                    st.write(response_text)
                    st.caption(kullanim)
                    st.session_state.messages.append({"role": "assistant", "content": response_text, "kullanim": kullanim})
                    
                    # Model grafik seçmese de tablo ve SQL gösterilir
                    if df is not None:
                        st.session_state.charts_history.append({
                            "baslik": (chart_config or {}).get("title") or user_input,
                            "config": chart_config,
                            "df": df,
                            "sql": sql_query
                        })
                        st.rerun()
                except Exception as e:
                    err_msg = str(e)
                    if any(code in err_msg for code in ["429", "RESOURCE_EXHAUSTED"]):
                        st.warning("⚠️ Tüm modellerde dakikalık kullanım limitine ulaşıldı. Lütfen 30-60 saniye bekleyin.")
                    elif any(code in err_msg for code in ["503", "UNAVAILABLE"]):
                        st.warning("⚠️ Google sunucularında anlık yoğunluk var. Lütfen birkaç saniye sonra tekrar deneyin.")
                    else:
                        st.error(f"Sorgu işlenirken bir hata oluştu: {err_msg}")

with right_col:
    st.subheader("📈 Dinamik Dashboard Paneli")

    if st.session_state.charts_history:
        for idx, item in enumerate(st.session_state.charts_history):
            cfg = item["config"]
            df = item["df"]
            sql = item.get("sql", "")

            st.markdown(f"### {item['baslik']}")
            
            # KPI Kartları
            for kolon, (baslik, deger) in zip(st.columns([1, 2, 2]), kpi_kartlari(df, sql)):
                kisa, tam = kisa_sayi(deger), tam_sayi(deger)
                # Sayı kısaltıldıysa tam hali ipucunda görünür
                kolon.metric(baslik, kisa, help=tam if tam != kisa else None)

            # Grafik
            if cfg is not None:
                fig = grafik_olustur(df, cfg)
                if fig is not None:
                    st.plotly_chart(fig, use_container_width=True, key=f"chart_{idx}")
                else:
                    st.warning("Bu sonuç için grafik çizilemedi. Veriler aşağıdaki tabloda.")

            # Veri tablosu
            if df.empty:
                st.info("Bu soruya uyan kayıt bulunamadı.")
            else:
                st.dataframe(df, use_container_width=True, hide_index=True)

            # SQL ve İndirme Butonları
            with st.expander("SQL Sorgusu ve İndirme"):
                if sql:
                    st.code(sql, language="sql")

                btn_col1, btn_col2 = st.columns(2)
                
                csv_data = df.to_csv(index=False).encode('utf-8')
                btn_col1.download_button(
                    label="📥 CSV Olarak İndir",
                    data=csv_data,
                    file_name=f"analiz_{idx}.csv",
                    mime="text/csv",
                    key=f"csv_btn_{idx}"
                )
                
                buffer = io.BytesIO()
                with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
                    df.to_excel(writer, index=False, sheet_name='Veri')
                
                btn_col2.download_button(
                    label="📥 Excel Olarak İndir",
                    data=buffer.getvalue(),
                    file_name=f"analiz_{idx}.xlsx",
                    mime="application/vnd.ms-excel",
                    key=f"excel_btn_{idx}"
                )
            
            st.divider()
    else:
        st.info("Henüz bir grafik oluşturulmadı. Sol panelden soru sorarak analiz başlatabilirsiniz.")

with kullanim_alani.container():
    st.markdown("---")
    st.markdown("**Bu oturumdaki kullanım**")
    st.write(st.session_state.toplam_kullanim.ozet())
    st.caption("Maliyet, Gemini'nin ücretli tarifesine göre tahmindir. Ücretsiz kotada ödeme yapılmaz.")
