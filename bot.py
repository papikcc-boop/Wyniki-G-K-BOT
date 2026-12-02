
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
        return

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


def get_table_data():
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

            rows.append({
                "position": int(pos),
                "team": team,
                "games": int(games),
                "points": int(points),
                "wins": int(wins),
                "draws": int(draws),
                "losses": int(losses),
                "goals": goals
            })

    rows.sort(key=lambda row: row["position"])

    if not rows:
        raise RuntimeError("Nie udało się pobrać tabeli!")

    return rows


def match_to_dict(match):
    return {
        "date": match["date"].isoformat(),
        "home": match["home"],
        "away": match["away"],
        "home_score": match["home_score"],
        "away_score": match["away_score"]
    }


def save_discord_data(matches, table, now):
    played = [
        match for match in matches
        if match["date"] <= now
        and match["home_score"].isdigit()
        and match["away_score"].isdigit()
    ]

    upcoming = [
        match for match in matches
        if match["date"] >= now
        and match["home_score"] == "-"
    ]

    played.sort(key=lambda match: match["date"], reverse=True)
    upcoming.sort(key=lambda match: match["date"])

    data = {
        "updated": now.isoformat(),
        "last_match": match_to_dict(played[0]) if played else None,
        "upcoming": [
            match_to_dict(match) for match in upcoming[:10]
        ],
        "table": table,
        "live": None
    }

    with open("discord_data.json", "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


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
    table_rows = get_table_data()

    # Dane dla przycisków Discorda
    save_discord_data(matches, table_rows, now)

    # Najbliższe spotkanie
    upcoming = [
        match for match in matches
        if match["date"] >= now
        and match["home_score"] == "-"
    ]

    upcoming.sort(key=lambda match: match["date"])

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
        match for match in matches
        if now - timedelta(hours=36) <= match["date"] <= now
        and match["home_score"].isdigit()
        and match["away_score"].isdigit()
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
    table = "\n".join(
        f"**{row['position']}. {row['team']}** — "
        f"{row['points']} pkt | {row['games']} m. | {row['goals']}"
        for row in table_rows
    )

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
