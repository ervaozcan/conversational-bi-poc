"""İş tanımları sözlüğü: her metriğin tek ve ortak hesabı.

Tanımlar bir dosyanın kolon adlarına değil, kavramlara (ciro, iade adedi...) bağlıdır. Hangi kolonun
hangi kavrama karşılık geldiğini model, yüklenen dosyanın şemasına bakarak bulur; böylece aynı tanım
"Toplam_Ciro" kolonunda da "tutar" kolonunda da çalışır.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Metrik:
    ad: str
    tanim: str
    gereken: dict  # kavram -> açıklama; adlar formüldeki {yer_tutucu}'larla aynıdır
    formul: str

    def sql(self, **kolonlar) -> str:
        """Formüldeki kavramların yerine gerçek kolon adlarını koyar."""
        return self.formul.format(**kolonlar)


CIRO = "satır tutarı; yoksa satış adedi x birim fiyat"

METRIKLER = [
    Metrik(
        ad="Sepet ortalaması",
        tanim="toplam ciro / sipariş sayısı",
        gereken={"ciro": CIRO, "siparis_no": "sipariş, fiş veya fatura numarası"},
        # Bir sipariş birden çok satır olabilir; AVG(ciro) satır ortalamasını verirdi
        formul="1.0 * SUM({ciro}) / NULLIF(COUNT(DISTINCT {siparis_no}), 0)",
    ),
    Metrik(
        ad="Net ciro",
        tanim="ciro - iadeler - indirimler",
        gereken={"ciro": CIRO, "iade_tutari": "iade edilen tutar; yoksa iade adedi x birim fiyat",
                 "indirim_tutari": "indirim veya iskonto tutarı; oran olarak tutuluyorsa ciro x oran"},
        # COALESCE toplamdan sonra: hiç iade yoksa sonuç NULL değil, iadesiz tutar olsun
        formul="SUM({ciro}) - COALESCE(SUM({iade_tutari}), 0) - COALESCE(SUM({indirim_tutari}), 0)",
    ),
    Metrik(
        ad="İade oranı (%)",
        tanim="iade edilen adet / satılan adet",
        gereken={"iade_adedi": "iade edilen adet", "satis_adedi": "iadeler dahil satılan adet"},
        formul="100.0 * COALESCE(SUM({iade_adedi}), 0) / NULLIF(SUM({satis_adedi}), 0)",
    ),
]

KURALLAR = """Sözlük Kuralları:
   - Bu metriklerden biri sorulduğunda yalnızca buradaki tanımı kullan; gerekirse filtre ve gruplama ekle.
   - Formüldeki adlar kavramdır, kolon adı değildir. Her kavramın karşılığını şemada ara; kolon adı farklı, kısaltılmış veya İngilizce olabilir (örn: iskonto, discount, return_qty).
   - İade bilgisi ayrı kolonda değil, durum veya işlem tipi gibi bir kolonun değerinde tutuluyor olabilir. Şemada böyle bir kolon varsa önce SELECT DISTINCT ile değerlerine bak; iade değeri varsa iade adedini ve iade tutarını o satırlardan topla.
   - Metriğin kendisi hazır bir kolonsa (örn: net_ciro) onu kullan, iade ve indirimi ikinci kez düşme.
   - Gereken kavramlardan biri bile veride yoksa metriği hesaplama, eksik olanı 0 sayma; hangi bilginin eksik olduğunu adıyla söyle.
   - Hesapladığında Özet bölümünde tanımı ve kullandığın kolonları kısaca belirt."""


def sozluk_metni() -> str:
    """Sözlüğün prompt'a eklenen hali."""
    satirlar = []
    for m in METRIKLER:
        satirlar.append(f"- {m.ad} = {m.tanim}")
        satirlar.append(f"   SQL: {m.sql(**{k: k for k in m.gereken})}")
        satirlar.append("   Gereken: " + "; ".join(f"{k} ({a})" for k, a in m.gereken.items()))
    return "\n".join(satirlar) + "\n\n" + KURALLAR
