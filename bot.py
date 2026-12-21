import os
import re
import time
from html import escape
from datetime import datetime
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

# Берём настройки из GitHub Secrets
TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
SEARCH_URL = os.environ["SEARCH_URL"]

SEEN_FILE = "seen_ads.txt"

MOVE_IN_MIN = datetime(2027, 2, 10)
MOVE_IN_MAX = datetime(2027, 3, 5)
MIN_DURATION_DAYS = 150

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
}

HIGHLIGHT_WORDS = ["unbefristet", "balkon", "altbau", "neubau", "aufzug", "anmeldung"]

def load_seen() -> set:
    if not os.path.exists(SEEN_FILE):
        return set()
    with open(SEEN_FILE, "r", encoding="utf-8") as f:
        return set(line.strip() for line in f if line.strip())

def save_seen(seen_ids: set):
    # Храним последние 1000 ID, чтобы файл не разрастался бесконечно
    recent_ids = sorted(seen_ids)[-1000:]
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(recent_ids) + "\n")

def send_telegram(text: str):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }
    try:
        r = requests.post(url, json=payload, timeout=10)
        if r.status_code != 200:
            print(f"Ошибка TG API: {r.text}")
    except Exception as e:
        print(f"Ошибка отправки в TG: {e}")

def check_dates(dates_str_list: list) -> bool:
    if not dates_str_list:
        return True
    parsed = []
    for d in dates_str_list:
        try:
            parsed.append(datetime.strptime(d, "%d.%m.%Y"))
        except ValueError:
            pass
    if not parsed:
        return True

    move_in = parsed[0]
    if not (MOVE_IN_MIN <= move_in <= MOVE_IN_MAX):
        return False

    if len(parsed) >= 2:
        move_out = parsed[1]
        if (move_out - move_in).days < MIN_DURATION_DAYS:
            return False

    return True

def main():
    is_first_run = not os.path.exists(SEEN_FILE)
    seen_ids = load_seen()

    try:
        resp = requests.get(SEARCH_URL, headers=HEADERS, timeout=15)
        print("Status code:", resp.status_code)
        print("HTML length:", len(resp.text))
        soup = BeautifulSoup(resp.text, "html.parser")
        cards = soup.select("a.wgg-list-card.offer_list_item")
        print("Found cards:", len(cards))
        if resp.status_code != 200:
            return
    except Exception as e:
        print(f"Ошибка сети: {e}")
        return

    soup = BeautifulSoup(resp.text, "html.parser")
    cards = soup.select("a.wgg-list-card.offer_list_item")

    new_count = 0
    for card in cards:
        ad_id = card.get("data-id")
        if not ad_id or ad_id in seen_ids:
            continue

        title_el = card.select_one("h2.card-offer-title")
        link = card.get("href")
        if not title_el or not link:
            continue

        title = title_el.get_text(strip=True)
        link = urljoin("https://www.wg-gesucht.de", link)
        seen_ids.add(ad_id)
        if is_first_run:
            continue

        card_text = card.get_text(" ", strip=True)
        card_text_lower = card_text.lower()

        dates = re.findall(r"\d{2}\.\d{2}\.\d{4}", card_text)
        if not check_dates(dates):
            continue

        price_match = re.search(r"(\d{3,4})\s*€", card_text)
        size_match = re.search(r"(\d{2,3})\s*m²", card_text)

        price = price_match.group(0) if price_match else "—"
        size_num = int(size_match.group(1)) if size_match else 0
        if size_num and size_num < 20:
            continue
        size = f"{size_num} m²" if size_num else "—"

        found_pluses = [w for w in HIGHLIGHT_WORDS if w in card_text_lower]
        pluses_str = f"\nПлюсы: {', '.join(found_pluses)}" if found_pluses else ""
        date_str = " - ".join(dates) if dates else "не указаны"

        message = (
            f"<b>{escape(title)}</b>\n\n"
            f"Цена: {price} | Площадь: {size}\n"
            f"Даты: {date_str}{pluses_str}\n\n"
            f"<a href='{escape(link, quote=True)}'>Открыть объявление</a>"
        )
        send_telegram(message)
        new_count += 1
        time.sleep(1)

    save_seen(seen_ids)
    if is_first_run:
        print("Первый запуск: база инициализирована без отправки сообщений.")
    else:
        print(f"Готово. Новых подходящих объявлений: {new_count}")

if __name__ == "__main__":
    main()
