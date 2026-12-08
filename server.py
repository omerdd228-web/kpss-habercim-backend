import time
from typing import Dict, List, Optional
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="KPSS Habercim API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory store (üretimde PostgreSQL/Supabase ile değiştirilebilir)
ACTIVE_SESSIONS: Dict[str, float] = {}
TOTAL_VISITS = 0

SAMPLE_LIVE_POSTINGS = [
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
        "notice": "Düzeltme İlanı",
        "noticeNote": "Büro Personeli nitelik kodlarına Siyaset Bilimi bölümü eklendi.",
        "officialUrl": "https://kariyerkapisi.gov.tr",
        "positions": [
            {
                "id": "alku-buro",
                "title": "Büro Personeli",
                "quota": 6,
                "edu": "lisans",
                "depts": ["iibf"],
                "deptText": "Kamu Yönetimi, Uluslararası İlişkiler, İktisat, İşletme, Maliye, ÇEKO veya Siyaset Bilimi.",
                "code": "4421 / 4431",
                "scoreType": "P3",
                "minScore": 60,
                "maxAge": None,
                "gender": None,
                "license": None,
                "requiredCerts": [],
                "specialText": "Yazılı ve sözlü sınavsız KPSS P3 puan sıralamasıyla yerleştirme."
            }
        ]
    }
]


class HeartbeatPayload(BaseModel):
    session_id: str


@app.api_route("/", methods=["GET", "HEAD"])
@app.api_route("/api/health", methods=["GET", "HEAD"])
def health():
    return {"status": "ok", "service": "KPSS Habercim API"}


@app.get("/api/postings")
def get_postings():
    return {"postings": SAMPLE_LIVE_POSTINGS, "source": "live_api"}


@app.post("/api/heartbeat")
def heartbeat(payload: HeartbeatPayload):
    global TOTAL_VISITS
    now = time.time()
    if payload.session_id not in ACTIVE_SESSIONS:
        TOTAL_VISITS += 1
    ACTIVE_SESSIONS[payload.session_id] = now
    # 30 saniyeden eski oturumları temizle
    expired = [k for k, ts in ACTIVE_SESSIONS.items() if now - ts > 30]
    for k in expired:
        del ACTIVE_SESSIONS[k]
    return {
        "online_users": len(ACTIVE_SESSIONS),
        "total_visits": TOTAL_VISITS,
    }
