import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
from typing import Dict, List
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
import base64, re, secrets
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="KPSS Habercim Canlı API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

ACTIVE_SESSIONS: Dict[str, float] = {}
TOTAL_VISITS = 0
CACHE = {"ts": 0.0, "postings": []}

BASELINE_POSTINGS = [
    {
        "id": "icisleri_2026",
        "institution": "T.C. İçişleri Bakanlığı",
        "title": "1.170 Sözleşmeli (4/B) Personel Alımı",
        "source": "e-Devlet",
        "city": "Türkiye Geneli",
        "contractType": "4/B Sözleşmeli",
        "startDate": "2026-12-07",
        "endDate": "2026-12-11",
        "endTime": "16:00",
        "interview": True,
        "notice": "Aktif Başvuru",
        "noticeNote": "Son başvuru 11 Aralık 2026 saat 16.00 (e-Devlet).",
        "officialUrl": "https://www.turkiye.gov.tr/cumhurbaskanligi-kamu-ise-alim",
        "positions": [
            {
                "id": "icisleri-buro",
                "title": "Büro Personeli",
                "quota": 621,
                "edu": "lisans",
                "depts": ["all"],
                "deptText": "İlgili lisans programlarından mezun olmak.",
                "code": "4001 / 4421 / 4431",
                "scoreType": "P3",
                "minScore": 60,
                "maxAge": 35,
                "gender": None,
                "license": None,
                "requiredCerts": [],
                "specialText": "Merkez ve taşra birimlerinde 621 Büro Personeli alımı."
            }
        ]
    },
    {
        "id": "alku-2026",
        "institution": "Alanya Alaaddin Keykubat Üniversitesi",
        "title": "23 Sözleşmeli (4/B) Personel Alımı",
        "source": "Resmî Gazete",
        "city": "Antalya",
        "contractType": "4/B Sözleşmeli",
        "startDate": "2026-12-08",
        "endDate": "2026-12-22",
        "endTime": "13:00",
        "interview": False,
        "officialUrl": "https://www.turkiye.gov.tr/cumhurbaskanligi-kamu-ise-alim",
        "positions": [
            {
                "id": "alku-buro",
                "title": "Büro Personeli",
                "quota": 6,
                "edu": "lisans",
                "depts": ["isletme", "iktisat", "ekonomi", "maliye", "kamu_yonetimi", "siyaset_bilimi", "uluslararasi_iliskiler", "ceko"],
                "deptText": "İİBF / SBF (İşletme, İktisat, Maliye, Kamu Yönetimi, ÇEKO, Uluslararası İlişkiler).",
                "code": "4421 / 4431",
                "scoreType": "P3",
                "minScore": 60,
                "maxAge": None,
                "gender": None,
                "license": None,
                "requiredCerts": [],
                "specialText": "Mülakatsız KPSS P3 puan sıralamasıyla yerleştirme."
            }
        ]
    },
    {
        "id": "kgm-2026",
        "institution": "Karayolları Genel Müdürlüğü (KGM)",
        "title": "14 Sözleşmeli Personel Alımı",
        "source": "ilan.gov.tr",
        "city": "Ankara",
        "contractType": "4/B Sözleşmeli",
        "startDate": "2026-12-03",
        "endDate": "2026-12-17",
        "endTime": "23:59",
        "interview": False,
        "officialUrl": "https://www.turkiye.gov.tr/karayollari-kariyer-kapisi-kamu-ise-alim",
        "positions": [
            {
                "id": "kgm-makine",
                "title": "Makine Mühendisi",
                "quota": 7,
                "edu": "lisans",
                "depts": ["makine_muh"],
                "deptText": "Makine Mühendisliği lisans mezunu olmak.",
                "code": "4639",
                "scoreType": "P3",
                "minScore": 70,
                "maxAge": None,
                "gender": None,
                "license": None,
                "requiredCerts": ["travel"],
                "specialText": "2026 KPSS P3 en az 70 puan; arazi çalışmasına uygunluk."
            }
        ]
    }
]

TURKEY_CITIES = [
    "Adana", "Ankara", "Antalya", "Aydın", "Balıkesir", "Bursa", "Denizli",
    "Diyarbakır", "Edirne", "Elazığ", "Erzurum", "Eskişehir", "Gaziantep",
    "Hatay", "Isparta", "İstanbul", "İzmir", "Kahramanmaraş", "Kayseri",
    "Kocaeli", "Konya", "Kütahya", "Malatya", "Manisa", "Mardin", "Mersin",
    "Muğla", "Ordu", "Rize", "Sakarya", "Samsun", "Sivas", "Şanlıurfa",
    "Tekirdağ", "Trabzon", "Van", "Zonguldak"
]



def _is_valid_recruitment_announcement(txt: str) -> bool:
    low = re.sub(r"\s+", " ", (txt or "").lower()).strip()
    if len(low) < 12:
        return False
    reject_terms = [
        "atık", "ihale", "artırma", "satış", "özelleştirme", "yönetmeliğ",
        "tebliğ", "genelge", "tarife", "mahkeme ilan", "tebligat", "iflas",
        "konkordato", "imar plan", "kamulaştırma", "gümrük", "kadro ihdas",
        "kadro ve pozisyonların", "atama karar", "hizmet alım", "mal alım",
        "yapım işi", "danışmanlık hizmeti"
    ]
    if any(r in low for r in reject_terms):
        return False
    accept_terms = [
        "personel alım", "memur alım", "sözleşmeli personel", "işçi alım",
        "kamu personeli", "uzman yardımc", "müfettiş yardımc", "denetmen yardımc",
        "zabıt katib", "infaz ve koruma", "mübaşir", "4/b", "kpss", "ekpss",
        "giriş sınavı", "sınav ilanı", "sınav duyuru", "öğretim eleman",
        "araştırma görevli", "öğretim görevli", "mühendis alım", "hemşire alım",
        "sözleşmeli alım", "personel istihdam"
    ]
    return any(a in low for a in accept_terms)


def scrape_resmi_gazete() -> List[dict]:
    url = "https://www.resmigazete.gov.tr/"
    headers = {"User-Agent": "Mozilla/5.0 (compatible; KPSSHabercimBot/3.0)"}
    results: List[dict] = []
    try:
        with httpx.Client(timeout=10.0, follow_redirects=True) as client:
            resp = client.get(url, headers=headers)
            resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        today_str = datetime.utcnow().strftime("%Y-%m-%d")
        end_str = (datetime.utcnow() + timedelta(days=14)).strftime("%Y-%m-%d")
        seen_links = set()

        for a in soup.find_all("a", href=True):
            txt = re.sub(r"^[\s\-–—]+", "", " ".join(a.get_text(" ", strip=True).split()))
            low = txt.lower()
            if not _is_valid_recruitment_announcement(txt):
                continue
            href = a["href"].strip()
            if not href or href == "#" or href.startswith("#"):
                continue
            full_url = urllib.parse.urljoin(url, href)
            if full_url in seen_links:
                continue
            seen_links.add(full_url)
            city = next((c for c in TURKEY_CITIES if c.lower() in low), "Türkiye Geneli")
            uid = f"rg-{abs(hash(full_url)) % 1000000}"
            results.append({
                "id": uid,
                "institution": txt[:75],
                "title": f"Resmî Gazete İlanı — {txt[:90]}",
                "source": "Resmî Gazete",
                "city": city,
                "contractType": "Kamu / Resmî Gazete",
                "startDate": today_str,
                "endDate": end_str,
                "interview": ("mülakat" in low or "sözlü" in low),
                "ekpss": ("ekpss" in low),
                "notice": "Resmî Gazete",
                "noticeNote": "Doğrudan resmigazete.gov.tr üzerinden çekildi.",
                "officialUrl": full_url,
                "positions": [{
                    "id": f"{uid}-pos",
                    "title": txt[:60],
                    "quota": _extract_meta_from_text(txt)["quota"],
                    "edu": _extract_meta_from_text(txt)["edu"],
                    "depts": _extract_meta_from_text(txt)["depts"],
                    "deptText": "Resmî Gazete ilan metnindeki mezuniyet şartları geçerlidir.",
                    "code": _extract_meta_from_text(txt)["code"],
                    "scoreType": _extract_meta_from_text(txt)["scoreType"],
                    "minScore": _extract_meta_from_text(txt)["minScore"],
                    "maxAge": _extract_meta_from_text(txt)["maxAge"] or 35,
                    "gender": _extract_meta_from_text(txt)["gender"],
                    "license": None,
                    "requiredCerts": _extract_meta_from_text(txt)["requiredCerts"],
                    "specialText": txt
                }]
            })
            if len(results) >= 10:
                break
    except Exception:
        pass
    return results


TR_MONTHS = {
    "ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6,
    "temmuz": 7, "ağustos": 8, "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12
}


def _parse_tr_date(text: str):
    if not text:
        return None
    low = text.lower()
    m = re.search(r"(\d{1,2})\s+(ocak|şubat|mart|nisan|mayıs|haziran|temmuz|ağustos|eylül|ekim|kasım|aralık)\s+(20\d{2})", low)
    if m:
        try:
            return datetime(int(m.group(3)), TR_MONTHS[m.group(2)], int(m.group(1)))
        except Exception:
            pass
    m2 = re.search(r"(\d{1,2})[./](\d{1,2})[./](20\d{2})", low)
    if m2:
        try:
            return datetime(int(m2.group(3)), int(m2.group(2)), int(m2.group(1)))
        except Exception:
            pass
    return None


def scrape_osym_kpss() -> List[dict]:
    url = "https://www.osym.gov.tr/SinavGrubu/Index/3"
    headers = {"User-Agent": "Mozilla/5.0 (compatible; KPSSHabercimBot/3.3)"}
    results: List[dict] = []
    try:
        now_dt = datetime.utcnow()
        today_str = now_dt.strftime("%Y-%m-%d")
        seen_links = set()

        with httpx.Client(timeout=10.0, follow_redirects=True) as client:
            resp = client.get(url, headers=headers)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")

            for a in soup.find_all("a", href=True):
                href = a["href"].strip()
                if not href or href == "#" or href.startswith("#") or "javascript:" in href.lower():
                    continue
                txt = " ".join(a.get_text(" ", strip=True).split())
                low = txt.lower()
                if len(txt) < 20:
                    continue
                is_active_apply = any(k in low for k in ["başvuruların alınması", "başvurularının alınması", "tercih alınması", "tercihlerinin alınması"])
                is_non_apply = any(k in low for k in ["sonuçları", "sıralama", "cevap", "kitapçığ", "giriş belge", "açıklandı"])
                if not is_active_apply or is_non_apply:
                    continue
                if any(r in low for r in ["atık", "ihale", "yönetmeliğ", "tebliğ", "mahkeme"]):
                    continue
                full_url = urllib.parse.urljoin("https://www.osym.gov.tr/", href)
                if full_url.rstrip("/") == "https://www.osym.gov.tr" or full_url in seen_links:
                    continue
                seen_links.add(full_url)

                # Satırdaki veya detay sayfasındaki gerçek tarihi kontrol et; eski ayların duyurularını kesinlikle ele
                now_tr_date = (now_dt + timedelta(hours=3)).date()
                row_text = a.parent.get_text(" ", strip=True) if a.parent else txt
                pub_dt = _parse_tr_date(row_text) or _parse_tr_date(txt)
                if pub_dt and (now_tr_date - pub_dt.date()).days > 25:
                    continue

                end_dt = None
                try:
                    d_resp = client.get(full_url, headers=headers, timeout=6.0)
                    if d_resp.status_code == 200:
                        d_txt = BeautifulSoup(d_resp.text, "html.parser").get_text(" ", strip=True)
                        if not pub_dt:
                            pub_dt = _parse_tr_date(d_txt[:800])
                        if pub_dt and (now_tr_date - pub_dt.date()).days > 25:
                            continue
                        # "27 Ağustos-8 Eylül 2026" veya "4-14 Aralık 2026" gibi tüm tarih aralıklarının son tarihini yakala
                        all_ranges = re.findall(r"\d{1,2}(?:\s+(?:ocak|şubat|mart|nisan|mayıs|haziran|temmuz|ağustos|eylül|ekim|kasım|aralık))?\s*-\s*(\d{1,2})\s+(ocak|şubat|mart|nisan|mayıs|haziran|temmuz|ağustos|eylül|ekim|kasım|aralık)\s+(20\d{2})", d_txt.lower())
                        if all_ranges:
                            g_day, g_mon, g_yr = all_ranges[0]
                            end_dt = datetime(int(g_yr), TR_MONTHS[g_mon], int(g_day))
                except Exception:
                    pass

                # Gerçek bitiş tarihi doğrulanamıyorsa veya tarihi geçmişse kesinlikle ekleme
                if not end_dt or end_dt.date() < now_tr_date:
                    continue

                start_str = pub_dt.strftime("%Y-%m-%d") if pub_dt else today_str
                end_str = end_dt.strftime("%Y-%m-%d")
                meta = _extract_meta_from_text(txt)
                uid = f"osym-{abs(hash(full_url)) % 1000000}"
                results.append({
                    "id": uid,
                    "institution": "T.C. ÖSYM Başkanlığı",
                    "title": txt[:100],
                    "source": "ÖSYM Resmî",
                    "city": "Türkiye Geneli",
                    "contractType": "Merkezi / ÖSYM Başvurusu",
                    "startDate": start_str,
                    "endDate": end_str,
                    "interview": False,
                    "ekpss": ("ekpss" in low),
                    "notice": "Doğrulanmış ÖSYM Duyurusu",
                    "noticeNote": "Önce ÖSYM İlan & Kılavuz sayfasından tarihleri doğrulayın, ardından e-Devlet ile ÖSYM AİS'e giriş yapın.",
                    "officialUrl": full_url,
                    "positions": [{
                        "id": f"{uid}-pos",
                        "title": txt[:60],
                        "quota": 1,
                        "edu": meta["edu"],
                        "depts": ["all"],
                        "deptText": "ÖSYM KPSS kılavuz ve başvuru şartları geçerlidir.",
                        "code": "4001",
                        "scoreType": meta["scoreType"],
                        "minScore": 60,
                        "maxAge": 35,
                        "gender": None,
                        "license": None,
                        "requiredCerts": [],
                        "specialText": txt
                    }]
                })
                if len(results) >= 6:
                    break
    except Exception:
        pass
    return results


def scrape_live_kpss_rss() -> List[dict]:
    query = urllib.parse.quote("KPSS sözleşmeli personel alımı OR memur alımı when:7d")
    url = f"https://news.google.com/rss/search?q={query}&hl=tr&gl=TR&ceid=TR:tr"
    headers = {"User-Agent": "Mozilla/5.0 (compatible; KPSSHabercimBot/2.0)"}
    results: List[dict] = []
    try:
        with httpx.Client(timeout=10.0, follow_redirects=True) as client:
            resp = client.get(url, headers=headers)
            resp.raise_for_status()
        root = ET.fromstring(resp.text)
        today_str = datetime.utcnow().strftime("%Y-%m-%d")
        end_str = (datetime.utcnow() + timedelta(days=14)).strftime("%Y-%m-%d")

        for idx, item in enumerate(root.findall(".//item")[:15]):
            raw_title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            if not raw_title or not link:
                continue
            clean_title = raw_title.split(" - ")[0].strip()
            low = clean_title.lower()
            city = next((c for c in TURKEY_CITIES if c.lower() in low), "Türkiye Geneli")
            no_kpss = "şartsız" in low or "kpss'siz" in low
            uid = f"live-{idx}-{abs(hash(clean_title)) % 100000}"

            results.append({
                "id": uid,
                "institution": clean_title[:75],
                "title": f"Kaynak: {raw_title.split(' - ')[-1].strip()}" if " - " in raw_title else "Kamu Alım Duyurusu",
                "source": "Canlı Akış",
                "city": city,
                "contractType": "4/B Sözleşmeli / Kamu",
                "startDate": today_str,
                "endDate": end_str,
                "interview": ("mülakat" in low or "sözlü" in low),
                "ekpss": ("ekpss" in low),
                "notice": "Canlı İlan",
                "noticeNote": "Otomatik canlı taramadan çekildi.",
                "officialUrl": link,
                "positions": [
                    {
                        "id": f"{uid}-pos",
                        "title": "Sözleşmeli / Kamu Personeli Alımı",
                        "quota": 1,
                        "edu": "lisans",
                        "depts": ["all"],
                        "deptText": "İlgili mezuniyet ve ilan şartları geçerlidir.",
                        "code": "4001",
                        "scoreType": "NONE" if no_kpss else "P3",
                        "minScore": 0 if no_kpss else 60,
                        "maxAge": 35,
                        "gender": None,
                        "license": None,
                        "requiredCerts": [],
                        "specialText": f"Canlı kaynaktan otomatik çekildi: {raw_title}"
                    }
                ]
            })
    except Exception:
        pass
    return results




def _extract_meta_from_text(txt: str) -> dict:
    low = (txt or "").lower()
    city = next((c for c in TURKEY_CITIES if c.lower() in low), "Türkiye Geneli")
    quota = 1
    qm = re.search(r"(\d{1,4})\s*(?:adet\s*)?(?:sözleşmeli\s*)?(?:personel|memur|mühendis|hemşire|tekniker|teknisyen|büro|destek|uzman|müfettiş|zabıt|infaz|güvenlik|kadro)", low)
    if qm:
        try:
            q_val = int(qm.group(1))
            if 1 <= q_val <= 9999:
                quota = q_val
        except Exception:
            pass
    no_kpss = ("şartsız" in low or "kpss'siz" in low or "kpsssiz" in low)
    if "ön lisans" in low or "önlisans" in low or "p93" in low or "tekniker" in low or "orman muhafaza" in low:
        edu, score_type, min_score = "onlisans", ("NONE" if no_kpss else "P93"), (0 if no_kpss else 60)
    elif "lise" in low or "ortaöğretim" in low or "p94" in low or "teknisyen" in low:
        edu, score_type, min_score = "lise", ("NONE" if no_kpss else "P94"), (0 if no_kpss else 55)
    else:
        edu, score_type, min_score = "lisans", ("NONE" if no_kpss else "P3"), (0 if no_kpss else 60)

    depts = []
    dept_map = [
        ("makine mühendis", "makine_muh"),
        ("bilgisayar mühendis", "bilgisayar_muh"),
        ("yazılım mühendis", "yazilim_muh"),
        ("elektrik-elektronik", "elektrik_muh"),
        ("elektrik mühendis", "elektrik_muh"),
        ("inşaat mühendis", "insaat_muh"),
        ("harita mühendis", "harita_muh"),
        ("endüstri mühendis", "endustri_muh"),
        ("kimya mühendis", "kimya_muh"),
        ("çevre mühendis", "cevre_muh"),
        ("gıda mühendis", "gida_muh"),
        ("ziraat mühendis", "ziraat_muh"),
        ("orman mühendis", "orman_muh"),
        ("orman endüstri", "orman_endustri_muh"),
        ("su ürünleri", "su_urunleri_muh"),
        ("maden mühendis", "maden_muh"),
        ("jeoloji mühendis", "jeoloji_muh"),
        ("mimar", "mimarlik"),
        ("avukat", "hukuk"),
        ("hukuk", "hukuk"),
        ("veteriner", "veterinerlik"),
        ("biyolog", "biyoloji"),
        ("hemşire", "hemsirelik"),
        ("ebelik", "ebelik"),
        (" ebe ", "ebelik"),
        ("psikolog", "psikoloji"),
        ("diyetisyen", "diyetisyenlik"),
        ("eczacı", "eczacilik"),
        ("diş hekimi", "dis_hekimligi"),
        ("sosyal çalışmacı", "sosyal_hizmet"),
        ("sosyal hizmet", "sosyal_hizmet"),
        ("mütercim", "mutercim"),
        ("kütüphaneci", "bilgi_belge"),
        ("orman muhafaza", "ormancilik_onlisans"),
        ("restoratör", "mimari_restorasyon"),
        ("restorasyon", "mimari_restorasyon"),
        ("paramedik", "saglik_tek"),
        ("tıbbi sekreter", "tibbi_sekreterlik"),
        ("radyoloji", "radyoloji"),
        ("anestezi", "anestezi"),
        ("diyaliz", "diyaliz"),
    ]
    for kw, dk in dept_map:
        if kw in low and dk not in depts:
            depts.append(dk)

    if not depts:
        if "mühendis" in low:
            depts = ["makine_muh", "bilgisayar_muh", "yazilim_muh", "elektrik_muh", "insaat_muh", "harita_muh", "endustri_muh", "kimya_muh", "cevre_muh", "gida_muh", "ziraat_muh", "orman_muh", "maden_muh", "jeoloji_muh"]
            edu, score_type = "lisans", ("NONE" if no_kpss else "P3")
        elif "tabip" in low or "doktor" in low or "hekim" in low:
            depts = ["tip"]
            edu, score_type = "lisans", ("NONE" if no_kpss else "P3")
        elif "müfettiş" in low or "uzman yardımc" in low or "iibf" in low or "sbf" in low or "4421" in low or "4431" in low:
            depts = ["isletme", "iktisat", "ekonomi", "maliye", "kamu_yonetimi", "siyaset_bilimi", "uluslararasi_iliskiler", "ceko", "hukuk"]
            edu, score_type = "lisans", ("NONE" if no_kpss else "P3")
        elif "tekniker" in low:
            depts = ["bilgisayar_prog", "bilisim_guvenligi", "ag_isletmenligi", "makine_tekniker", "elektrik_tekniker", "insaat_tekniker", "harita_kadastro", "iklimlendirme", "otomotiv", "mekatronik_onlisans", "biyomedikal_onlisans"]
            edu, score_type = "onlisans", ("NONE" if no_kpss else "P93")
        elif "teknisyen" in low:
            depts = ["makine_lise", "elektrik_lise", "bilisim_lise", "insaat_lise", "metal_lise", "motor_lise", "tesisat_lise", "kimya_lise", "harita_lise"]
            edu, score_type = "lise", ("NONE" if no_kpss else "P94")

    if not depts:
        depts = ["all"]

    gender = "K" if "kadın" in low and "erkek" not in low else ("E" if "erkek" in low and "kadın" not in low else None)
    age_m = re.search(r"(3[0-5]|2[5-9])\s*yaş", low)
    max_age = int(age_m.group(1)) if age_m else None
    certs = []
    if "güvenlik" in low:
        certs.append("security")
    if "vardiya" in low:
        certs.append("7300")
    if "6225" in low or "bilgisayar sertifika" in low:
        certs.append("6225")

    code = "4001" if edu == "lisans" else ("3001" if edu == "onlisans" else "2001")
    if depts != ["all"]:
        code = "Bölüm Şartlı"

    return {
        "city": city,
        "quota": quota,
        "edu": edu,
        "scoreType": score_type,
        "minScore": min_score,
        "depts": depts,
        "code": code,
        "gender": gender,
        "maxAge": max_age,
        "requiredCerts": certs,
        "interview": ("mülakat" in low or "sözlü" in low),
        "ekpss": ("ekpss" in low),
    }


def scrape_kariyer_kapisi() -> List[dict]:
    headers = {"User-Agent": "Mozilla/5.0 (compatible; KPSSHabercimBot/3.2)"}
    results: List[dict] = []
    seen_links = set()
    today_str = datetime.utcnow().strftime("%Y-%m-%d")
    end_str = (datetime.utcnow() + timedelta(days=14)).strftime("%Y-%m-%d")

    for base_url in ["https://kariyerkapisi.gov.tr/isealim", "https://kariyerkapisi.cbiko.gov.tr/isealim"]:
        try:
            with httpx.Client(timeout=8.0, follow_redirects=True) as client:
                resp = client.get(base_url, headers=headers)
                resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")
            for a in soup.find_all("a", href=True):
                href = a["href"].strip()
                txt = " ".join(a.get_text(" ", strip=True).split())
                if len(txt) < 12:
                    continue
                low = txt.lower()
                if not _is_valid_recruitment_announcement(txt):
                    continue
                full_url = urllib.parse.urljoin(base_url, href)
                if full_url in seen_links:
                    continue
                seen_links.add(full_url)
                meta = _extract_meta_from_text(txt)
                uid = f"kk-{abs(hash(full_url)) % 1000000}"
                results.append({
                    "id": uid,
                    "institution": txt[:75],
                    "title": f"Kariyer Kapısı — {txt[:85]}",
                    "source": "Kariyer Kapısı",
                    "city": meta["city"],
                    "contractType": "4/B Sözleşmeli / Kamu",
                    "startDate": today_str,
                    "endDate": end_str,
                    "interview": meta["interview"],
                    "ekpss": meta["ekpss"],
                    "notice": "Kariyer Kapısı",
                    "noticeNote": "Doğrudan Kariyer Kapısı üzerinden çekildi.",
                    "officialUrl": full_url,
                    "positions": [{
                        "id": f"{uid}-pos",
                        "title": txt[:60],
                        "quota": meta["quota"],
                        "edu": meta["edu"],
                        "depts": ["all"],
                        "deptText": "Kariyer Kapısı ilan detayındaki mezuniyet şartları geçerlidir.",
                        "code": "4001",
                        "scoreType": meta["scoreType"],
                        "minScore": meta["minScore"],
                        "maxAge": 35,
                        "gender": None,
                        "license": None,
                        "requiredCerts": [],
                        "specialText": txt
                    }]
                })
                if len(results) >= 8:
                    return results
        except Exception:
            pass

    if len(results) < 3:
        try:
            q = urllib.parse.quote('"Kariyer Kapısı" ("personel alımı" OR "memur alımı" OR "sözleşmeli") when:14d')
            rss_url = f"https://news.google.com/rss/search?q={q}&hl=tr&gl=TR&ceid=TR:tr"
            with httpx.Client(timeout=8.0, follow_redirects=True) as client:
                resp = client.get(rss_url, headers=headers)
                resp.raise_for_status()
            root = ET.fromstring(resp.text)
            for item in root.findall(".//item")[:8]:
                raw_title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                if not raw_title or not link:
                    continue
                clean_title = raw_title.split(" - ")[0].strip()
                if not _is_valid_recruitment_announcement(clean_title) or link in seen_links:
                    continue
                seen_links.add(link)
                meta = _extract_meta_from_text(clean_title)
                uid = f"kk-rss-{abs(hash(clean_title)) % 1000000}"
                results.append({
                    "id": uid,
                    "institution": clean_title[:75],
                    "title": f"Kariyer Kapısı Haberi — {clean_title[:80]}",
                    "source": "Canlı Akış",
                    "city": meta["city"],
                    "contractType": "4/B Sözleşmeli / Kamu",
                    "startDate": today_str,
                    "endDate": end_str,
                    "interview": meta["interview"],
                    "ekpss": meta["ekpss"],
                    "notice": "Kariyer Kapısı",
                    "noticeNote": "Kariyer Kapısı güncel ilan taramasından eklendi.",
                    "officialUrl": link,
                    "positions": [{
                        "id": f"{uid}-pos",
                        "title": "Kariyer Kapısı Personel Alımı",
                        "quota": meta["quota"],
                        "edu": meta["edu"],
                        "depts": ["all"],
                        "deptText": "Başvuru ve mezuniyet detayları Kariyer Kapısı ekranındadır.",
                        "code": "4001",
                        "scoreType": meta["scoreType"],
                        "minScore": meta["minScore"],
                        "maxAge": 35,
                        "gender": None,
                        "license": None,
                        "requiredCerts": [],
                        "specialText": clean_title
                    }]
                })
                if len(results) >= 8:
                    break
        except Exception:
            pass
    return results


def scrape_ilan_gov_tr() -> List[dict]:
    headers = {"User-Agent": "Mozilla/5.0 (compatible; KPSSHabercimBot/3.2)"}
    results: List[dict] = []
    seen_links = set()
    today_str = datetime.utcnow().strftime("%Y-%m-%d")
    end_str = (datetime.utcnow() + timedelta(days=14)).strftime("%Y-%m-%d")

    try:
        api_url = "https://www.ilan.gov.tr/api/services/app/AdDetail/GetAdDetailList"
        payload = {"keys": ["personel"], "categoryId": 9, "skipCount": 0, "maxResultCount": 10}
        with httpx.Client(timeout=8.0, follow_redirects=True) as client:
            resp = client.post(api_url, json=payload, headers={**headers, "Accept": "application/json"})
            if resp.status_code == 200:
                data = resp.json()
                ads = (data.get("result") or {}).get("ads") or []
                for ad in ads[:8]:
                    ad_id = ad.get("id") or ad.get("adId")
                    title = " ".join(str(ad.get("title") or ad.get("adTitle") or "").split())
                    if not title or not _is_valid_recruitment_announcement(title):
                        continue
                    url_slug = ad.get("urlStr") or f"ilan-{ad_id}"
                    full_url = f"https://www.ilan.gov.tr/ilan/{ad_id}/kamu-akademik-personel-{url_slug}" if ad_id else "https://www.ilan.gov.tr/ilan/kategori/9/kamu-akademik-personel"
                    if full_url in seen_links:
                        continue
                    seen_links.add(full_url)
                    meta = _extract_meta_from_text(title)
                    uid = f"igov-{ad_id or abs(hash(title)) % 1000000}"
                    results.append({
                        "id": uid,
                        "institution": (ad.get("advertiserName") or title)[:75],
                        "title": f"ilan.gov.tr — {title[:85]}",
                        "source": "ilan.gov.tr",
                        "city": ad.get("addressCityName") or meta["city"],
                        "contractType": "Kamu / ilan.gov.tr",
                        "startDate": today_str,
                        "endDate": end_str,
                        "interview": meta["interview"],
                        "ekpss": meta["ekpss"],
                        "notice": "ilan.gov.tr",
                        "noticeNote": "Doğrudan ilan.gov.tr Kamu & Akademik Personel kategorisinden çekildi.",
                        "officialUrl": full_url,
                        "positions": [{
                            "id": f"{uid}-pos",
                            "title": title[:60],
                            "quota": meta["quota"],
                            "edu": meta["edu"],
                            "depts": ["all"],
                            "deptText": "ilan.gov.tr ilan metnindeki mezuniyet şartları geçerlidir.",
                            "code": "4001",
                            "scoreType": meta["scoreType"],
                            "minScore": meta["minScore"],
                            "maxAge": 35,
                            "gender": None,
                            "license": None,
                            "requiredCerts": [],
                            "specialText": title
                        }]
                    })
    except Exception:
        pass

    if len(results) < 3:
        try:
            q = urllib.parse.quote('site:ilan.gov.tr ("personel" OR "memur" OR "sözleşmeli") when:14d')
            rss_url = f"https://news.google.com/rss/search?q={q}&hl=tr&gl=TR&ceid=TR:tr"
            with httpx.Client(timeout=8.0, follow_redirects=True) as client:
                resp = client.get(rss_url, headers=headers)
                resp.raise_for_status()
            root = ET.fromstring(resp.text)
            for item in root.findall(".//item")[:8]:
                raw_title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                if not raw_title or not link:
                    continue
                clean_title = raw_title.split(" - ")[0].strip()
                if link in seen_links:
                    continue
                seen_links.add(link)
                meta = _extract_meta_from_text(clean_title)
                uid = f"igov-rss-{abs(hash(clean_title)) % 1000000}"
                results.append({
                    "id": uid,
                    "institution": clean_title[:75],
                    "title": f"ilan.gov.tr Haberi — {clean_title[:85]}",
                    "source": "Canlı Akış",
                    "city": meta["city"],
                    "contractType": "Kamu / ilan.gov.tr",
                    "startDate": today_str,
                    "endDate": end_str,
                    "interview": meta["interview"],
                    "ekpss": meta["ekpss"],
                    "notice": "ilan.gov.tr",
                    "noticeNote": "ilan.gov.tr güncel kamu ilanlarından eklendi.",
                    "officialUrl": link,
                    "positions": [{
                        "id": f"{uid}-pos",
                        "title": "Kamu / Sözleşmeli Personel Alımı",
                        "quota": meta["quota"],
                        "edu": meta["edu"],
                        "depts": meta["depts"],
                        "deptText": "ilan.gov.tr ilan metnindeki mezuniyet şartları geçerlidir.",
                        "code": meta["code"],
                        "scoreType": meta["scoreType"],
                        "minScore": meta["minScore"],
                        "maxAge": meta["maxAge"] or 35,
                        "gender": meta["gender"],
                        "license": None,
                        "requiredCerts": meta["requiredCerts"],
                        "specialText": clean_title
                    }]
                })
                if len(results) >= 8:
                    break
        except Exception:
            pass
    return results


class HeartbeatPayload(BaseModel):
    session_id: str


@app.api_route("/", methods=["GET", "HEAD"])
@app.api_route("/api/health", methods=["GET", "HEAD"])
def health():
    return {"status": "ok", "service": "KPSS Habercim Canlı API"}


def _is_official_gov_url(url: str) -> bool:
    try:
        host = (urllib.parse.urlparse(url or "").hostname or "").lower()
        return any(host == d or host.endswith("." + d) for d in ("gov.tr", "edu.tr", "bel.tr", "pol.tr", "tsk.tr", "k12.tr"))
    except Exception:
        return False


def _today_tr_iso() -> str:
    return (datetime.utcnow() + timedelta(hours=3)).strftime("%Y-%m-%d")


def _merge_unique_postings(groups: List[List[dict]]) -> List[dict]:
    merged: List[dict] = []
    seen_ids = set()
    seen_inst_src = set()
    today_tr = _today_tr_iso()
    for grp in groups:
        for p in grp:
            pid = p.get("id")
            end_d = (p.get("endDate") or "").strip()
            if not pid or pid in seen_ids:
                continue
            if p.get("source") != "Canlı Akış" and not _is_official_gov_url(p.get("officialUrl", "")):
                p = {**p, "source": "Canlı Akış"}
            if end_d and end_d < today_tr:
                continue
            inst_key = (re.sub(r"[^a-z0-9çğıöşü]", "", (p.get("institution") or "").lower())[:36], (p.get("source") or "").lower())
            if inst_key[0] and inst_key in seen_inst_src:
                continue
            seen_ids.add(pid)
            if inst_key[0]:
                seen_inst_src.add(inst_key)
            merged.append(p)
    return merged


@app.get("/api/postings")
def get_postings(force: bool = False):
    now = time.time()
    if force or now - CACHE["ts"] > 300 or not CACHE["postings"]:
        rg_items = scrape_resmi_gazete()
        osym_items = scrape_osym_kpss()
        kk_items = scrape_kariyer_kapisi()
        igov_items = scrape_ilan_gov_tr()
        live_items = scrape_live_kpss_rss()
        CACHE["postings"] = _merge_unique_postings([
            BASELINE_POSTINGS, kk_items, igov_items, rg_items, osym_items, live_items
        ])
        _annotate_posting_changes(CACHE["postings"])
        CACHE["ts"] = now
    now_tr_dt = datetime.utcnow() + timedelta(hours=3)
    today_tr = now_tr_dt.strftime("%Y-%m-%d")
    now_hm = now_tr_dt.strftime("%H:%M")

    def _is_expired(p_item: dict) -> bool:
        ed = (p_item.get("endDate") or "").strip()
        if not ed:
            return False
        if ed < today_tr:
            return True
        if ed > today_tr:
            return False
        et = (p_item.get("endTime") or "").strip()
        if not et:
            note_txt = f"{p_item.get('noticeNote') or ''} {p_item.get('title') or ''}".lower()
            tm = re.search(r"(?:saat\s*|sonu\s+\d{1,2}\s+[a-zçğıöşü]+\s+)(\d{1,2})[:.](\d{2})|(\d{1,2})[:.](\d{2})\s*(?:['’]?[ae]\s*kadar|['’]?t[ae]|['’]?d[ae])", note_txt)
            if tm:
                hh = tm.group(1) or tm.group(3)
                mm = tm.group(2) or tm.group(4)
                if hh and mm:
                    et = f"{int(hh):02d}:{int(mm):02d}"
        if et and now_hm >= et:
            return True
        return False

    active_postings = [p for p in CACHE["postings"] if not _is_expired(p)]
    return {"postings": active_postings, "source": "live_scraper", "count": len(active_postings)}


@app.api_route("/api/postings/refresh", methods=["GET", "POST"])
def refresh_postings():
    CACHE["ts"] = 0
    return get_postings(force=True)


@app.post("/api/heartbeat")
def heartbeat(payload: HeartbeatPayload):
    global TOTAL_VISITS
    now = time.time()
    sid = re.sub(r"[^a-zA-Z0-9_-]", "", (payload.session_id or "").strip())[:64]
    if sid:
        if sid not in ACTIVE_SESSIONS:
            TOTAL_VISITS += 1
        ACTIVE_SESSIONS[sid] = now
        ACTIVE_VISITORS[sid] = now
    expired = [k for k, ts in ACTIVE_SESSIONS.items() if now - ts > 25.0]
    for k in expired:
        del ACTIVE_SESSIONS[k]
    count = _cleanup_active_visitors(now)
    return {
        "online_users": max(1, count),
        "total_visits": TOTAL_VISITS,
    }


PDF_STORE = {}


class PdfUploadPayload(BaseModel):
    filename: str = "mulakat-dosyasi.pdf"
    pdf_base64: str


@app.post("/api/pdf-token")
def create_pdf_token(payload: PdfUploadPayload):
    now = time.time()
    expired = [k for k, v in PDF_STORE.items() if now - v["ts"] > 300]
    for k in expired:
        del PDF_STORE[k]
    try:
        raw = base64.b64decode(payload.pdf_base64)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid base64 PDF")
    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="PDF too large")
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "-", payload.filename or "mulakat-dosyasi.pdf")
    if not safe_name.lower().endswith(".pdf"):
        safe_name += ".pdf"
    token = secrets.token_urlsafe(16)
    PDF_STORE[token] = {"bytes": raw, "filename": safe_name, "ts": now}
    return {"token": token, "download_path": f"/api/pdf-file/{token}"}


@app.get("/api/pdf-file/{token}")
def download_pdf_file(token: str):
    item = PDF_STORE.get(token)
    if not item or time.time() - item["ts"] > 300:
        raise HTTPException(status_code=404, detail="PDF link expired or not found")
    return Response(
        content=item["bytes"],
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{item["filename"]}"',
            "Cache-Control": "no-store",
        },
    )


# =========================================================================
# TELEGRAM ARKA PLAN BİLDİRİM & TAKİP MOTORU (v5)
# =========================================================================
import asyncio
import json
import os
from pathlib import Path

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
WATCH_FILE = Path(__file__).parent / "watch_subscriptions.json"
WATCH_SUBS: Dict[str, dict] = {}


def _load_watch_subs():
    global WATCH_SUBS
    try:
        if WATCH_FILE.exists():
            data = json.loads(WATCH_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                WATCH_SUBS = data
    except Exception:
        WATCH_SUBS = {}


def _save_watch_subs():
    try:
        WATCH_FILE.write_text(json.dumps(WATCH_SUBS, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


_load_watch_subs()


def send_telegram_message(chat_id: str, text: str) -> bool:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip() or TELEGRAM_BOT_TOKEN
    if not token or not chat_id:
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        with httpx.Client(timeout=10.0) as client:
            r = client.post(
                url,
                json={
                    "chat_id": str(chat_id).strip(),
                    "text": text,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": False,
                },
            )
            return r.status_code == 200
    except Exception:
        return False


def refresh_postings_cache() -> List[dict]:
    rg_items = scrape_resmi_gazete()
    osym_items = scrape_osym_kpss()
    live_items = scrape_live_kpss_rss()
    CACHE["postings"] = BASELINE_POSTINGS + rg_items + osym_items + live_items
    _annotate_posting_changes(CACHE["postings"])
    CACHE["ts"] = time.time()
    return CACHE["postings"]


def check_and_notify_subscribers() -> int:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip() or TELEGRAM_BOT_TOKEN
    if not token or not WATCH_SUBS:
        return 0
    postings = refresh_postings_cache()
    sent_count = 0
    for chat_id, sub in list(WATCH_SUBS.items()):
        keywords = [k.strip().lower() for k in sub.get("keywords", []) if k and len(k.strip()) >= 3]
        notify_all_news = bool(sub.get("notify_all_news", False))
        sent_keys = set(sub.get("sent_keys", []))

        for p in postings:
            p_key = (p.get("officialUrl") or p.get("id") or "").strip()
            if not p_key or p_key in sent_keys:
                continue
            source = p.get("source", "")
            hay = f"{p.get('institution', '')} {p.get('title', '')}".lower()

            matched_kw = None
            for kw in keywords:
                parts = [w for w in kw.split() if len(w) > 2]
                if parts and all(w in hay for w in parts):
                    matched_kw = kw
                    break

            should_send = False
            if matched_kw:
                should_send = True
            elif notify_all_news and source == "Canlı Akış":
                should_send = True

            if should_send:
                badge = "📢 Resmî İlan" if source != "Canlı Akış" else "📰 Canlı Akış Haberi"
                inst = (p.get("institution") or "Kamu Alımı").replace("<", "").replace(">", "")
                title = (p.get("title") or "").replace("<", "").replace(">", "")
                link = (p.get("officialUrl") or "").strip()
                msg = f"<b>{badge}</b>\n{inst}"
                if title and title != inst:
                    msg += f"\n<i>{title}</i>"
                if matched_kw:
                    msg += f"\n🔎 Takip: <code>{matched_kw}</code>"
                if link:
                    msg += f'\n🔗 <a href="{link}">İlana / Habere Git</a>'
                if send_telegram_message(chat_id, msg):
                    sent_keys.add(p_key)
                    sent_count += 1

        sub["sent_keys"] = list(sent_keys)[-300:]
    _save_watch_subs()
    return sent_count


class WatchPayload(BaseModel):
    chat_id: str
    keywords: List[str] = []
    notify_all_news: bool = False


class WatchTestPayload(BaseModel):
    chat_id: str


@app.get("/api/watch/status")
def watch_status():
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip() or TELEGRAM_BOT_TOKEN
    return {
        "telegram_configured": bool(token),
        "subscribers_count": len(WATCH_SUBS),
        "last_cache_ts": CACHE["ts"],
    }


@app.post("/api/watch")
def upsert_watch(payload: WatchPayload):
    cid = (payload.chat_id or "").strip()
    if not cid:
        raise HTTPException(status_code=400, detail="chat_id gerekli")
    existing = WATCH_SUBS.get(cid, {})
    WATCH_SUBS[cid] = {
        "keywords": [k.strip() for k in payload.keywords if k and k.strip()][:50],
        "notify_all_news": bool(payload.notify_all_news),
        "sent_keys": existing.get("sent_keys", []),
        "updated_at": time.time(),
    }
    _save_watch_subs()
    return {"status": "ok", "keywords_count": len(WATCH_SUBS[cid]["keywords"])}


@app.post("/api/watch/test")
def test_watch(payload: WatchTestPayload):
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip() or TELEGRAM_BOT_TOKEN
    if not token:
        raise HTTPException(status_code=503, detail="Sunucuda TELEGRAM_BOT_TOKEN tanımlı değil.")
    ok = send_telegram_message(
        payload.chat_id,
        "✅ <b>KPSS Habercim</b> Telegram bildiriminiz aktif! Takip ettiğiniz kurumlar için yeni ilan/haber çıktığında buradan bildirim alacaksınız."
    )
    if not ok:
        raise HTTPException(status_code=400, detail="Mesaj gönderilemedi. Chat ID'yi ve bota /start verdiğinizi kontrol edin.")
    return {"status": "sent"}


@app.api_route("/api/watch/check-now", methods=["GET", "POST"])
def trigger_watch_check():
    sent = check_and_notify_subscribers()
    return {"status": "ok", "notifications_sent": sent}


@app.on_event("startup")
async def start_background_watcher():
    async def _loop():
        while True:
            try:
                await asyncio.to_thread(check_and_notify_subscribers)
            except Exception:
                pass
            await asyncio.sleep(300)
    asyncio.create_task(_loop())


# =========================================================================
# DOĞRUDAN TELEFON BİLDİRİMİ (WEB PUSH + PWA) MOTORU (v6)
# =========================================================================
from fastapi.responses import HTMLResponse, JSONResponse
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization

VAPID_FILE = Path(__file__).parent / "vapid_keys.json"
PUSH_FILE = Path(__file__).parent / "push_subscriptions.json"
POSTING_HISTORY_FILE = Path(__file__).parent / "posting_history.json"
POSTING_HISTORY: Dict[str, dict] = {}


def _load_posting_history():
    global POSTING_HISTORY
    if POSTING_HISTORY_FILE.exists():
        try:
            d = json.loads(POSTING_HISTORY_FILE.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                POSTING_HISTORY = d
        except Exception:
            POSTING_HISTORY = {}


def _save_posting_history():
    try:
        POSTING_HISTORY_FILE.write_text(json.dumps(POSTING_HISTORY, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _annotate_posting_changes(postings: List[dict]) -> None:
    history_changed = False
    for p in postings:
        if p.get("source") == "Canlı Akış":
            continue
        p_key = (p.get("officialUrl") or p.get("id") or "").strip()
        if not p_key:
            continue
        cur_end = (p.get("endDate") or "").strip()
        cur_title = (p.get("title") or "").strip()
        cur_quota = sum(int(pos.get("quota") or 0) for pos in (p.get("positions") or []))
        prev = POSTING_HISTORY.get(p_key)
        if prev:
            note = None
            diffs = []
            if cur_end and prev.get("endDate") and cur_end != prev.get("endDate"):
                note = f"Son gün güncellendi ({prev['endDate']} → {cur_end})"
                diffs.append({"field": "Son Başvuru Tarihi", "old": prev["endDate"], "new": cur_end})
            if cur_quota > 0 and prev.get("quota", 0) > 0 and cur_quota != prev.get("quota"):
                if not note:
                    note = f"Kontenjan güncellendi ({prev['quota']} → {cur_quota})"
                diffs.append({"field": "Toplam Kontenjan", "old": str(prev["quota"]), "new": str(cur_quota)})
            if cur_title and prev.get("title") and cur_title != prev.get("title"):
                if not note:
                    note = "İlan metni/başlığı güncellendi"
                diffs.append({"field": "İlan Başlığı", "old": prev["title"], "new": cur_title})
            if note:
                p["changeNote"] = note
                p["changeDiffs"] = diffs
                p["changedAt"] = datetime.utcnow().strftime("%Y-%m-%d %H:%M")
                prev["lastChangeNote"] = note
                prev["changeDiffs"] = diffs
                prev["changedAt"] = p["changedAt"]
                history_changed = True
            elif prev.get("lastChangeNote"):
                p["changeNote"] = prev["lastChangeNote"]
                p["changeDiffs"] = prev.get("changeDiffs", [])
                p["changedAt"] = prev.get("changedAt", "")
            if prev.get("endDate") != cur_end or prev.get("quota") != cur_quota or prev.get("title") != cur_title:
                prev["endDate"] = cur_end
                prev["quota"] = cur_quota
                prev["title"] = cur_title
                history_changed = True
        else:
            POSTING_HISTORY[p_key] = {"endDate": cur_end, "quota": cur_quota, "title": cur_title}
            history_changed = True
    if history_changed:
        _save_posting_history()


_load_posting_history()
PUSH_SUBS: Dict[str, dict] = {}


def _load_or_create_vapid():
    env_priv = os.getenv("VAPID_PRIVATE_KEY", "").strip()
    env_pub = os.getenv("VAPID_PUBLIC_KEY", "").strip()
    if env_priv and env_pub:
        return env_priv, env_pub
    try:
        if VAPID_FILE.exists():
            d = json.loads(VAPID_FILE.read_text(encoding="utf-8"))
            if d.get("private_key") and d.get("public_key"):
                return d["private_key"], d["public_key"]
    except Exception:
        pass
    # Generate P-256 ECDSA keypair in base64url raw format for pywebpush + browser PushManager
    priv_key = ec.generate_private_key(ec.SECP256R1())
    priv_num = priv_key.private_numbers().private_value
    priv_bytes = priv_num.to_bytes(32, "big")
    pub_bytes = priv_key.public_key().public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    b64_priv = base64.urlsafe_b64encode(priv_bytes).rstrip(b"=").decode("ascii")
    b64_pub = base64.urlsafe_b64encode(pub_bytes).rstrip(b"=").decode("ascii")
    try:
        VAPID_FILE.write_text(
            json.dumps({"private_key": b64_priv, "public_key": b64_pub}, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass
    return b64_priv, b64_pub


VAPID_PRIVATE_KEY, VAPID_PUBLIC_KEY = _load_or_create_vapid()


def _load_push_subs():
    global PUSH_SUBS
    try:
        if PUSH_FILE.exists():
            d = json.loads(PUSH_FILE.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                PUSH_SUBS = d
    except Exception:
        PUSH_SUBS = {}


def _save_push_subs():
    try:
        PUSH_FILE.write_text(json.dumps(PUSH_SUBS, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


_load_push_subs()


def send_web_push(subscription: dict, title: str, body: str, url: str = "/app") -> str:
    try:
        from pywebpush import webpush, WebPushException
    except ImportError:
        return "missing_pywebpush"
    try:
        payload = json.dumps({"title": title, "body": body, "url": url}, ensure_ascii=False)
        webpush(
            subscription_info=subscription,
            data=payload,
            vapid_private_key=VAPID_PRIVATE_KEY,
            vapid_claims={"sub": "mailto:bildirim@kpsshabercim.app"},
        )
        return "ok"
    except WebPushException as ex:
        if ex.response is not None and ex.response.status_code in (404, 410):
            return "expired"
        return "error"
    except Exception:
        return "error"


def check_and_notify_push() -> int:
    if not PUSH_SUBS:
        return 0
    postings = CACHE["postings"] if (time.time() - CACHE["ts"] < 120 and CACHE["postings"]) else refresh_postings_cache()
    sent_count = 0
    expired_endpoints = []
    for endpoint, sub in list(PUSH_SUBS.items()):
        keywords = [k.strip().lower() for k in sub.get("keywords", []) if k and len(k.strip()) >= 3]
        prof = sub.get("profile") or {}
        profile_match_enabled = bool(sub.get("profile_match_enabled", False)) and bool(prof.get("edu"))
        remind_24h = bool(sub.get("remind_24h", True))
        result_week = bool(sub.get("result_week", True))
        applied_jobs = sub.get("applied_jobs") or []
        if not keywords and not profile_match_enabled and not (result_week and applied_jobs):
            continue
        sent_keys = set(sub.get("sent_keys", []))
        sent_titles = set(sub.get("sent_titles", []))
        sent_24h_keys = set(sub.get("sent_24h_keys", []))
        sent_result_keys = set(sub.get("sent_result_keys", []))
        sent_change_keys = set(sub.get("sent_change_keys", []))
        sub_obj = sub.get("subscription") or {}
        if not sub_obj.get("endpoint"):
            continue

        now_dt = datetime.utcnow() + timedelta(hours=3)

        def _matches_profile(posting):
            if not profile_match_enabled or posting.get("source") == "Canlı Akış":
                return False
            p_edu = (prof.get("edu") or "").lower()
            p_dept = (prof.get("dept") or "").lower()
            p_stype = (prof.get("scoreType") or "P3").upper()
            try:
                p_score = float(prof.get("score") or 0)
            except Exception:
                p_score = 0.0
            extra_scores = prof.get("extraScores") or {}
            p_gender = (prof.get("gender") or "").upper()
            try:
                p_age = int(prof.get("age") or 0)
            except Exception:
                p_age = 0
            for pos in (posting.get("positions") or []):
                if (pos.get("edu") or "").lower() != p_edu:
                    continue
                depts = [d.lower() for d in (pos.get("depts") or [])]
                if depts and "all" not in depts and "any" not in depts and p_dept not in depts:
                    continue
                pos_gender = (pos.get("gender") or "").upper()
                if pos_gender in ("E", "K") and p_gender in ("E", "K") and p_gender != pos_gender:
                    continue
                pos_max_age = pos.get("maxAge")
                if pos_max_age and p_age > 0 and p_age > int(pos_max_age):
                    continue
                stype = (pos.get("scoreType") or "P3").upper()
                min_sc = float(pos.get("minScore") or 0)
                cand_scores = []
                if stype == p_stype and p_score > 0:
                    cand_scores.append(p_score)
                try:
                    ex_val = float(extra_scores.get(stype) or 0)
                    if ex_val > 0:
                        cand_scores.append(ex_val)
                except Exception:
                    pass
                best_sc = max(cand_scores) if cand_scores else None
                if stype == "NONE" or (best_sc is not None and best_sc >= min_sc):
                    return True
            return False

        for p in postings:
            p_key = (p.get("officialUrl") or p.get("id") or "").strip()
            norm_title = re.sub(r"[^a-zçğıöşü0-9]", "", (p.get("institution") or p.get("title") or "").lower())[:45]
            if not p_key:
                continue
            source = p.get("source", "")
            hay = f"{p.get('institution', '')} {p.get('title', '')}".lower()

            matched_kw = None
            for kw in keywords:
                parts = [w for w in kw.split() if len(w) > 2]
                if parts and all(w in hay for w in parts):
                    matched_kw = kw
                    break

            prof_matched = _matches_profile(p)

            # 1) Yeni ilan / haber bildirimi
            if (matched_kw or prof_matched) and p_key not in sent_keys and not (norm_title and norm_title in sent_titles):
                badge = "Profiline Uygun İlan" if (prof_matched and not matched_kw) else ("Resmî İlan" if source != "Canlı Akış" else "Canlı Akış")
                inst = p.get("institution") or "Kamu Alımı"
                title = f"{badge}: {inst[:70]}"
                body = p.get("title") or "Detaylar için dokunun."
                link = (p.get("officialUrl") or "/app").strip()
                res = send_web_push(sub_obj, title, body[:160], link)
                if res == "ok":
                    sent_keys.add(p_key)
                    if norm_title:
                        sent_titles.add(norm_title)
                    sent_count += 1
                elif res == "expired":
                    expired_endpoints.append(endpoint)
                    break

            # 1b) İlan değişiklik / düzeltme radarı bildirimi
            chg_note = p.get("changeNote")
            if chg_note and source != "Canlı Akış" and (matched_kw or prof_matched):
                chg_key = f"{p_key}:{chg_note}"
                if chg_key not in sent_change_keys:
                    inst = p.get("institution") or "Kamu Alımı"
                    res = send_web_push(
                        sub_obj,
                        f"İlan Güncellendi: {inst[:60]}",
                        f"{chg_note} — {p.get('title', '')[:95]}",
                        (p.get("officialUrl") or "/app").strip(),
                    )
                    if res == "ok":
                        sent_change_keys.add(chg_key)
                        sent_count += 1
                    elif res == "expired":
                        expired_endpoints.append(endpoint)
                        break

            # 2) Son 24 saat hatırlatması (resmî ilanlar için)
            if remind_24h and source != "Canlı Akış" and (matched_kw or prof_matched) and p.get("endDate") and p_key not in sent_24h_keys:
                try:
                    end_dt = datetime.strptime(p["endDate"], "%Y-%m-%d") + timedelta(hours=17)
                    hrs_left = (end_dt - now_dt).total_seconds() / 3600.0
                    if 0 < hrs_left <= 24:
                        inst = p.get("institution") or "Kamu Alımı"
                        res = send_web_push(
                            sub_obj,
                            f"Son 24 Saat! {inst[:65]}",
                            f"{p.get('title', '')[:110]} — Başvurular yarın sona eriyor.",
                            (p.get("officialUrl") or "/app").strip(),
                        )
                        if res == "ok":
                            sent_24h_keys.add(p_key)
                            sent_count += 1
                        elif res == "expired":
                            expired_endpoints.append(endpoint)
                            break
                except Exception:
                    pass

        # 3) Başvurulan ilanlar için tahmini sonuç haftası bildirimi (~15 iş günü / 14-22 takvim günü)
        if result_week and applied_jobs and endpoint not in expired_endpoints:
            for aj in applied_jobs:
                end_str = (aj.get("endDate") or "").strip()
                if not end_str:
                    continue
                try:
                    end_date_obj = datetime.strptime(end_str, "%Y-%m-%d").date()
                    days_since_end = (now_dt.date() - end_date_obj).days
                    if 14 <= days_since_end <= 22:
                        inst = (aj.get("institution") or "Kamu Kurumu").strip()
                        r_key = f"{aj.get('id') or inst}:{end_str}"
                        if r_key not in sent_result_keys:
                            res = send_web_push(
                                sub_obj,
                                f"Sonuç Haftası: {inst[:60]}",
                                f"Başvuru bitişinden {days_since_end} gün geçti (~15 iş günü). Sonuç duyurularını kontrol et.",
                                (aj.get("officialUrl") or "/app").strip(),
                            )
                            if res == "ok":
                                sent_result_keys.add(r_key)
                                sent_count += 1
                            elif res == "expired":
                                expired_endpoints.append(endpoint)
                                break
                except Exception:
                    pass

        sub["sent_keys"] = list(sent_keys)[-300:]
        sub["sent_titles"] = list(sent_titles)[-300:]
        sub["sent_24h_keys"] = list(sent_24h_keys)[-300:]
        sub["sent_result_keys"] = list(sent_result_keys)[-300:]
        sub["sent_change_keys"] = list(sent_change_keys)[-300:]

    for ep in expired_endpoints:
        PUSH_SUBS.pop(ep, None)
    _save_push_subs()
    return sent_count


@app.get("/app")
def serve_pwa_app():
    app_file = Path(__file__).parent / "kadrobul.html"
    if not app_file.exists():
        raise HTTPException(status_code=404, detail="kadrobul.html not bundled")
    return HTMLResponse(content=app_file.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store, no-cache, must-revalidate"})


@app.get("/manifest.webmanifest")
def serve_manifest():
    return JSONResponse(
        content={
            "name": "KPSS Habercim",
            "short_name": "KPSS Habercim",
            "start_url": "/app",
            "display": "standalone",
            "background_color": "#0b0d17",
            "theme_color": "#4f46e5",
        },
        media_type="application/manifest+json",
    )


@app.get("/sw.js")
def serve_service_worker():
    sw_code = """self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('push', (event) => {
  let data = { title: 'KPSS Habercim', body: 'Yeni bir kamu alım duyurusu var.', url: '/app' };
  try { if (event.data) data = Object.assign(data, event.data.json()); } catch (e) {}
  event.waitUntil(
    self.registration.showNotification(data.title, {
      body: data.body,
      tag: 'kpss-habercim-' + Date.now(),
      data: { url: data.url || '/app' }
    })
  );
});
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const targetUrl = (event.notification.data && event.notification.data.url) || '/app';
  event.waitUntil(clients.openWindow(targetUrl));
});
"""
    return Response(content=sw_code, media_type="application/javascript")


@app.get("/api/push/vapid-public-key")
def get_vapid_public_key():
    return {"publicKey": VAPID_PUBLIC_KEY}


class PushSubscribePayload(BaseModel):
    subscription: dict
    keywords: List[str] = []
    notify_all_news: bool = False
    profile: dict = None
    profile_match_enabled: bool = False
    remind_24h: bool = True
    result_week: bool = True
    applied_jobs: List[dict] = []


class PushTestPayload(BaseModel):
    endpoint: str


@app.post("/api/push/subscribe")
def subscribe_push(payload: PushSubscribePayload):
    ep = (payload.subscription or {}).get("endpoint", "").strip()
    if not ep:
        raise HTTPException(status_code=400, detail="Geçersiz push aboneliği")
    existing = PUSH_SUBS.get(ep, {})
    PUSH_SUBS[ep] = {
        "subscription": payload.subscription,
        "keywords": [k.strip() for k in payload.keywords if k and k.strip()][:50],
        "notify_all_news": bool(payload.notify_all_news),
        "profile": payload.profile or existing.get("profile") or {},
        "profile_match_enabled": bool(payload.profile_match_enabled),
        "remind_24h": bool(payload.remind_24h),
        "result_week": bool(payload.result_week),
        "applied_jobs": [
            {
                "id": str(j.get("id") or "")[:80],
                "institution": str(j.get("institution") or "Kamu Kurumu")[:120],
                "endDate": str(j.get("endDate") or "")[:10],
                "officialUrl": str(j.get("officialUrl") or "/app")[:240],
            }
            for j in (payload.applied_jobs or [])[:40]
            if isinstance(j, dict) and j.get("endDate")
        ],
        "sent_keys": existing.get("sent_keys", []),
        "sent_titles": existing.get("sent_titles", []),
        "sent_24h_keys": existing.get("sent_24h_keys", []),
        "sent_result_keys": existing.get("sent_result_keys", []),
        "sent_change_keys": existing.get("sent_change_keys", []),
        "updated_at": time.time(),
    }
    _save_push_subs()
    return {"status": "ok", "keywords_count": len(PUSH_SUBS[ep]["keywords"])}


@app.post("/api/push/unsubscribe")
def unsubscribe_push(payload: PushTestPayload):
    ep = (payload.endpoint or "").strip()
    if ep and ep in PUSH_SUBS:
        PUSH_SUBS.pop(ep, None)
        _save_push_subs()
    return {"status": "unsubscribed"}


@app.post("/api/push/test")
def test_push(payload: PushTestPayload):
    sub = PUSH_SUBS.get((payload.endpoint or "").strip())
    if not sub:
        raise HTTPException(status_code=404, detail="Abonelik bulunamadı. Önce Telefona Bildirimi Aç'a basın.")
    res = send_web_push(
        sub["subscription"],
        "KPSS Habercim Bildirim Testi",
        "Doğrudan telefon bildiriminiz aktif! Takip ettiğiniz ilanlar buraya düşecek.",
        "/app",
    )
    if res != "ok":
        raise HTTPException(status_code=500, detail=f"Push gönderilemedi ({res}).")
    return {"status": "sent"}


@app.api_route("/api/push/check-now", methods=["GET", "POST"])
def trigger_push_check():
    tg_sent = check_and_notify_subscribers()
    push_sent = check_and_notify_push()
    return {"status": "ok", "push_sent": push_sent, "telegram_sent": tg_sent}


@app.on_event("startup")
async def start_push_background_watcher():
    async def _push_loop():
        while True:
            try:
                await asyncio.to_thread(check_and_notify_push)
            except Exception:
                pass
            await asyncio.sleep(300)
    asyncio.create_task(_push_loop())

# =============================================================================
# GERÇEK CANLI ZİYARETÇİ SAYACI (/api/presence - 25 sn aktif pencere + anlık ayrılma)
# =============================================================================
ACTIVE_VISITORS: Dict[str, float] = {}


class PresencePingPayload(BaseModel):
    session_id: str = ""


def _cleanup_active_visitors(now_ts: float) -> int:
    stale = [k for k, ts in ACTIVE_VISITORS.items() if now_ts - ts > 25.0]
    for k in stale:
        ACTIVE_VISITORS.pop(k, None)
    return len(ACTIVE_VISITORS)


@app.post("/api/presence")
def ping_presence(payload: PresencePingPayload):
    now_ts = time.time()
    sid = re.sub(r"[^a-zA-Z0-9_-]", "", (payload.session_id or "").strip())[:64]
    if sid:
        ACTIVE_VISITORS[sid] = now_ts
    count = _cleanup_active_visitors(now_ts)
    return {"active_users": max(1, count)}


@app.post("/api/presence/leave")
def leave_presence(payload: PresencePingPayload):
    now_ts = time.time()
    sid = re.sub(r"[^a-zA-Z0-9_-]", "", (payload.session_id or "").strip())[:64]
    if sid:
        ACTIVE_VISITORS.pop(sid, None)
        ACTIVE_SESSIONS.pop(sid, None)
    count = _cleanup_active_visitors(now_ts)
    return {"active_users": max(0, count)}


@app.get("/api/presence")
def get_presence():
    now_ts = time.time()
    count = _cleanup_active_visitors(now_ts)
    return {"active_users": max(1, count)}

