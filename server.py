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
        "id": "icisleri-2026",
        "institution": "T.C. İçişleri Bakanlığı",
        "title": "1.170 Sözleşmeli (4/B) Personel Alımı",
        "source": "e-Devlet",
        "city": "Türkiye Geneli",
        "contractType": "4/B Sözleşmeli",
        "startDate": "2026-12-07",
        "endDate": "2026-12-11",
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
        "interview": False,
        "officialUrl": "https://www.turkiye.gov.tr/cumhurbaskanligi-kamu-ise-alim",
        "positions": [
            {
                "id": "alku-buro",
                "title": "Büro Personeli",
                "quota": 6,
                "edu": "lisans",
                "depts": ["all"],
                "deptText": "İİBF / SBF / İlgili lisans programları.",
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
            txt = " ".join(a.get_text(" ", strip=True).split())
            low = txt.lower()
            if len(txt) < 12:
                continue
            if not any(k in low for k in ["personel", "memur", "sözleşmeli", "alım", "kadro", "öğretim", "uzman"]):
                continue
            href = a["href"].strip()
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
                    "quota": 1,
                    "edu": "lisans",
                    "depts": ["all"],
                    "deptText": "Resmî Gazete ilan metnindeki mezuniyet şartları geçerlidir.",
                    "code": "4001",
                    "scoreType": "P3",
                    "minScore": 60,
                    "maxAge": 35,
                    "gender": None,
                    "license": None,
                    "requiredCerts": [],
                    "specialText": txt
                }]
            })
            if len(results) >= 10:
                break
    except Exception:
        pass
    return results


def scrape_osym_kpss() -> List[dict]:
    url = "https://www.osym.gov.tr/SinavGrubu/Index/3"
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
            txt = " ".join(a.get_text(" ", strip=True).split())
            low = txt.lower()
            if len(txt) < 15:
                continue
            if not any(k in low for k in ["kpss", "yerleştirme", "tercih", "kılavuz", "başvuru"]):
                continue
            href = a["href"].strip()
            full_url = urllib.parse.urljoin("https://www.osym.gov.tr/", href)
            if full_url in seen_links:
                continue
            seen_links.add(full_url)
            uid = f"osym-{abs(hash(full_url)) % 1000000}"
            results.append({
                "id": uid,
                "institution": "T.C. ÖSYM Başkanlığı",
                "title": txt[:100],
                "source": "ÖSYM Resmî",
                "city": "Türkiye Geneli",
                "contractType": "Merkezi / ÖSYM Duyurusu",
                "startDate": today_str,
                "endDate": end_str,
                "interview": False,
                "ekpss": ("ekpss" in low),
                "notice": "ÖSYM Duyuru",
                "noticeNote": "Doğrudan osym.gov.tr KPSS sayfasından çekildi.",
                "officialUrl": full_url,
                "positions": [{
                    "id": f"{uid}-pos",
                    "title": txt[:60],
                    "quota": 1,
                    "edu": "lisans",
                    "depts": ["all"],
                    "deptText": "ÖSYM KPSS kılavuz ve duyuru şartları geçerlidir.",
                    "code": "4001",
                    "scoreType": "P3",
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
                "title": raw_title[:100],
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
                        "title": clean_title[:60],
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


class HeartbeatPayload(BaseModel):
    session_id: str


@app.api_route("/", methods=["GET", "HEAD"])
@app.api_route("/api/health", methods=["GET", "HEAD"])
def health():
    return {"status": "ok", "service": "KPSS Habercim Canlı API"}


@app.get("/api/postings")
def get_postings():
    now = time.time()
    if now - CACHE["ts"] > 300 or not CACHE["postings"]:
        rg_items = scrape_resmi_gazete()
        osym_items = scrape_osym_kpss()
        live_items = scrape_live_kpss_rss()
        CACHE["postings"] = BASELINE_POSTINGS + rg_items + osym_items + live_items
        CACHE["ts"] = now
    return {"postings": CACHE["postings"], "source": "live_scraper", "count": len(CACHE["postings"])}


@app.post("/api/heartbeat")
def heartbeat(payload: HeartbeatPayload):
    global TOTAL_VISITS
    now = time.time()
    if payload.session_id not in ACTIVE_SESSIONS:
        TOTAL_VISITS += 1
    ACTIVE_SESSIONS[payload.session_id] = now
    expired = [k for k, ts in ACTIVE_SESSIONS.items() if now - ts > 30]
    for k in expired:
        del ACTIVE_SESSIONS[k]
    return {
        "online_users": len(ACTIVE_SESSIONS),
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
