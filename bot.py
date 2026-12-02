
import requests
import re
import json
import os
import hashlib
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from bs4 import BeautifulSoup

WEBHOOK = os.getenv("DISCORD_WEBHOOK")

MATCH_URL = "https://sandecja.pl/Rozgrywki/Terminarz-i-wyniki"
TABLE_URL = "https://sandecja.pl/Rozgrywki/Tabela-2-Liga"

TZ = ZoneInfo("Europe/Warsaw")

TEAMS = [
    "Znicz Pruszków", "Górnik Łęczna", "GKS Tychy",
    "Zawisza Bydgoszcz", "Chojniczanka Chojnice",
    "Sandecja Nowy Sącz", "Podhale Nowy Targ",
    "Lechia Zielona Góra", "Olimpia Grudziądz",
    "Stal Stalowa Wola", "Avia Świdnik",
    "Hutnik Kraków", "Legia II Warszawa",
    "Rekord Bielsko-Biała", "Sokół Kleczew",
    "Świt Szczecin", "Śląsk II Wrocław", "Resovia"
]

def get_page(url):
    response = requests.get(
        url,
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=30
    )
    response.raise_for_status()
    return BeautifulSoup(response.text, "html.parser").get_text(" ", strip=True)

def send(message):
    if not WEBHOOK:
        raise RuntimeError("Brak DISCORD_WEBHOOK!")

    response = requests.post(
        WEBHOOK,
        json={"content": message},
        timeout=20
    )
    response.raise_for_status()

def get_matches():
    text = get_page(MATCH_URL)
    segments = re.split(r"Betclic 2\. Liga", text, flags=re.I)
    matches = []

    for segment in segments[1:]:
        date = re.search(
            r"(\d{1,2})\s+(\d{1,2})\s+(\d{4})\s*/\s*godz\.\s*(\d{1,2}:\d{2})",
            segment,
            re.I
        )

        if not date:
            continue

        tail = segment[date.end():]

        result = re.search(
            r"(.+?)\s+(-|\d+)\s*:\s*(-|\d+)"
            r"\s+(-|\d+)\s*:\s*(-|\d+)"
            r"\s+(.+?)(?:Sprawdź tabelę|Kup bilet|©|$)",
            tail,
            re.I
        )

        if not result:
            continue

        day, month, year = map(int, date.groups()[:3])
        hour, minute = map(int, date.group(4).split(":"))

        home = result.group(1).strip()
        away = result.group(6).strip()

        # Tylko mecze pierwszej drużyny Sandecji
        if "Sandecja Nowy Sącz" not in (home, away):
            continue

        matches.append({
            "date": datetime(
                year, month, day, hour, minute, tzinfo=TZ
            ),
            "home": home,
            "away": away,
            "home_score": result.group(2),
            "away_score": result.group(3),
            "id": f"{year}-{month}-{day}-{home}-{away}"
        })

    if not matches:
        raise RuntimeError("Nie udało się odczytać terminarza!")

    return matches

def get_table():
    text = get_page(TABLE_URL)
    rows = []

    for team in TEAMS:
        pattern = (
            rf"(\d+)\s+{re.escape(team)}\s+"
            r"(\d+)\s+(\d+)\s+(\d+)\s+"
            r"(\d+)\s+(\d+)\s+(\d+:\d+)"
        )

        match = re.search(pattern, text, re.I)

        if match:
            pos, games, points, wins, draws, losses, goals = match.groups()
            rows.append(
                f"**{pos}. {team}** — {points} pkt | "
                f"{games} m. | {goals}"
            )

    if not rows:
        raise RuntimeError("Nie udało się pobrać tabeli!")

    return "\n".join(rows)

def load_state():
    try:
        with open("state.json", "r", encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError:
        return {
            "scores": {},
            "fixtures": [],
            "table_hash": ""
        }

def save_state(state):
    with open("state.json", "w", encoding="utf-8") as file:
        json.dump(state, file, ensure_ascii=False, indent=2)

def main():
    now = datetime.now(TZ)
    state = load_state()

    matches = get_matches()

    # Najbliższe spotkanie
    upcoming = [
        m for m in matches
        if m["date"] >= now
        and m["home_score"] == "-"
    ]

    upcoming.sort(key=lambda m: m["date"])

    for match in upcoming[:1]:
        if match["id"] not in state["fixtures"]:
            send(
                "⚪⚫ **NAJBLIŻSZY MECZ SANDECJI!**\n\n"
                f"⚽ {match['home']} — {match['away']}\n"
                f"📅 {match['date'].strftime('%d.%m.%Y %H:%M')}\n\n"
                "**AVE SANDECJA!**"
            )
            state["fixtures"].append(match["id"])

    # Wyniki z ostatnich 36 godzin
    recent = [
        m for m in matches
        if now - timedelta(hours=36) <= m["date"] <= now
        and m["home_score"].isdigit()
        and m["away_score"].isdigit()
    ]

    for match in recent:
        score = f"{match['home_score']}:{match['away_score']}"

        if state["scores"].get(match["id"]) != score:
            finished = now >= match["date"] + timedelta(hours=2)

            title = "🏁 KONIEC MECZU!" if finished else "⚽ AKTUALIZACJA WYNIKU"

            send(
                f"⚪⚫ **{title}**\n\n"
                f"**{match['home']} {score} {match['away']}**\n\n"
                "Źródło: oficjalna strona Sandecji."
            )

            state["scores"][match["id"]] = score

    # Tabela ligowa
    table = get_table()
    table_hash = hashlib.sha256(table.encode()).hexdigest()

    if table_hash != state["table_hash"]:
        send(
            "🏆 **TABELA BETCLIC 2. LIGI**\n\n"
            + table
            + "\n\n⚪⚫ **AVE SANDECJA!**"
        )
        state["table_hash"] = table_hash

    save_state(state)

if __name__ == "__main__":
    main()
