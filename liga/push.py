"""Powiadomienia web push. Treść szyfruje pywebpush, odczyta ją tylko urządzenie gracza."""
import json
import os
import re
from base64 import urlsafe_b64encode
from concurrent.futures import ThreadPoolExecutor

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

SITE = "https://hubertcior.github.io"  # kontakt dla operatorów powiadomień zamiast czyjegoś e-maila; musi być bez ścieżki
DAY = 24 * 3600
# Adres podaje przeglądarka gracza, więc serwer łączy się tylko ze znanymi operatorami.
HOSTS = re.compile(r"^https://(fcm\.googleapis\.com|([\w-]+\.)*push\.services\.mozilla\.com|([\w-]+\.)*push\.apple\.com|([\w-]+\.)*notify\.windows\.com)/")


def public_key() -> str | None:
    """Klucz dla przeglądarki. Bez skonfigurowanego klucza prywatnego strona nie proponuje powiadomień."""
    private = os.environ.get("VAPID_PRIVATE_KEY")
    if not private:
        return None
    raw = Vapid.from_string(private).public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return urlsafe_b64encode(raw).rstrip(b"=").decode()


def deliver(device: dict, message: dict, ttl: int) -> bool:
    """False, gdy urządzenie wypisało się z powiadomień i trzeba je usunąć."""
    try:
        webpush({"endpoint": device["endpoint"], "keys": {"p256dh": device["p256dh"], "auth": device["auth"]}},
                json.dumps(message, ensure_ascii=False), vapid_private_key=os.environ["VAPID_PRIVATE_KEY"],
                vapid_claims={"sub": SITE}, ttl=ttl, timeout=4)
    except WebPushException as e:
        code = getattr(e.response, "status_code", None)
        print(f"Powiadomienie: HTTP {code}")  # bez adresu urządzenia i nicku
        return code not in (404, 410)
    except Exception as e:  # powiadomienie jest dodatkiem: nie może zepsuć wyzwania ani rozliczenia
        print(f"Powiadomienie: {type(e).__name__}")
    return True


def send(conn, messages: dict, ttl: int = DAY) -> None:
    """messages: id gracza -> {title, body, page, tag}. Wywołuj po zapisaniu zmian w bazie."""
    if not messages or not os.environ.get("VAPID_PRIVATE_KEY"):
        return
    try:
        devices = conn.execute("select * from liga.devices where player_id = any(%s)", (list(messages),)).fetchall()
        conn.commit()  # nie trzymaj transakcji podczas wysyłki
        with ThreadPoolExecutor(10) as pool:
            alive = list(pool.map(lambda d: deliver(d, messages[d["player_id"]], ttl), devices))
        gone = [d["endpoint"] for d, ok in zip(devices, alive) if not ok]
        if gone:
            conn.execute("delete from liga.devices where endpoint = any(%s)", (gone,))
            conn.commit()
    except Exception as e:
        print(f"Powiadomienia: {type(e).__name__}")


def fought(battles: list[dict]) -> dict:
    """Wynik bitwy dla każdego, kto typował. Kilka bitew to jedna wiadomość."""
    out = {}
    for b in battles:
        best = [p for p in b["players"] if p.get("won")]
        for p in b["players"] if b["state"] == "done" else []:
            if "points" not in p:
                continue
            title = ("Remis w bitwie" if len(best) > 1 else "Wygrywasz bitwę") if p["won"] else "Bitwę wygrywa" + ("ją " if len(best) > 1 else " ") + " i ".join(x["nick"] for x in best)
            m, points = b["match"], f"{p['points']:.2f}".replace(".", ",")
            out.setdefault(p["id"], []).append((p["won"] and len(best) == 1, title, f"{m['home']} – {m['away']} {m['score']}. Twoje punkty: {points}."))
    return {p: {"title": x[0][1] if len(x) == 1 else f"Rozstrzygnięte bitwy: {len(x)}", "body": x[0][2] if len(x) == 1 else f"Wygrane: {sum(w for w, _, _ in x)}.",
                "page": "bitwy", "tag": "wyniki-bitew"} for p, x in out.items()}


def won(rows: list[dict]) -> dict:
    """Jedna wiadomość na gracza, także gdy wygrało kilka kuponów."""
    out = {}
    for r in rows:
        out.setdefault(r["player_id"], []).append(float(r["profit"]))
    points = lambda x: f"{x:+.2f} pkt".replace(".", ",")
    return {p: {"title": "Wygrany kupon" if len(x) == 1 else f"Wygrane kupony: {len(x)}", "body": f"{points(sum(x))} w lidze.",
                "page": "kupony", "tag": "kupony"} for p, x in out.items()}
