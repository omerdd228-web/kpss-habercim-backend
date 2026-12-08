"""
Resmî kamu ilan portalları için örnek zamanlanmış tarayıcı (cron job) taslağı.
Üretimde her 30 dakikada bir çalıştırılıp veritabanına yazacak şekilde kullanılır.
"""
import httpx
from bs4 import BeautifulSoup


def fetch_ilan_gov_tr_sample():
    url = "https://www.ilan.gov.tr"
    with httpx.Client(timeout=15.0) as client:
        resp = client.get(url)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        print("Sayfa başlığı:", soup.title.string if soup.title else "Yok")


if __name__ == "__main__":
    fetch_ilan_gov_tr_sample()
