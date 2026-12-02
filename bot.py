import requests
import os
from datetime import datetime

WEBHOOK = os.getenv("DISCORD_WEBHOOK")

def send_message(message):
    if not WEBHOOK:
        print("Brak webhooka!")
        return

    response = requests.post(
        WEBHOOK,
        json={"content": message}
    )
    response.raise_for_status()

def main():
    send_message(
        "⚪⚫ **SANDECJA BOT ONLINE!**\n"
        "Bot został uruchomiony i przygotowuje się "
        "do pobierania wyników Sandecji Nowy Sącz!"
    )

if __name__ == "__main__":
    main()
