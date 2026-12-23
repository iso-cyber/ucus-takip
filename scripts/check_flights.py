"""
GitHub Actions üzerinden ücretsiz çalışan canlı gidiş-dönüş uçak bileti tarayıcı.
SerpApi (Google Flights, aylık 250 ücretsiz arama) kullanır ve hedef fiyat altı
fırsatlarda Telegram Bot API üzerinden anlık bildirim gönderir.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import sys
import urllib.parse
from typing import Any

import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
RESULTS_PATH = ROOT / "data" / "results.json"
HISTORY_PATH = ROOT / "data" / "history.json"

SERPAPI_ENDPOINT = "https://serpapi.com/search.json"


def load_json(path: pathlib.Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: pathlib.Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def pick_check_windows(date_start: str, date_end: str, trip_days: int, max_windows: int = 1) -> list[tuple[str, str]]:
    """
    Aylık 250 ücretsiz SerpApi kotasını korumak için her rota başına
    hafta içi avantajlı örnek tarih penceresi (veya pencereleri) seçer.
    """
    start = dt.date.fromisoformat(date_start)
    end = dt.date.fromisoformat(date_end)
    if end < start:
        return []
    duration = max(2, int(trip_days))
    max_dep = end - dt.timedelta(days=duration - 1)
    if max_dep < start:
        return [(start.isoformat(), (start + dt.timedelta(days=duration - 1)).isoformat())]

    # Tüm olası başlangıç günleri arasından hafta içi (Sal/Çar/Pzt) öncelikli seç
    candidates: list[dt.date] = []
    cur = start
    while cur <= max_dep:
        candidates.append(cur)
        cur += dt.timedelta(days=1)

    # Salı (1) ve Çarşamba (2) çıkışlarını önceliklendir
    preferred = [d for d in candidates if d.weekday() in (1, 2)] or candidates
    if max_windows <= 1:
        # Her gün farklı bir hafta içi pencereyi döndürmek için gün modülünü kullan
        idx = dt.date.today().toordinal() % len(preferred)
        dep = preferred[idx]
        ret = dep + dt.timedelta(days=duration - 1)
        return [(dep.isoformat(), ret.isoformat())]

    step = max(1, len(preferred) // max_windows)
    chosen = preferred[::step][:max_windows]
    return [(d.isoformat(), (d + dt.timedelta(days=duration - 1)).isoformat()) for d in chosen]


def build_google_flights_url(origin: str, dest: str, dep: str, ret: str, currency: str = "TRY") -> str:
    q = f"Flights to {dest} from {origin} on {dep} through {ret}"
    return f"https://www.google.com/travel/flights?q={urllib.parse.quote(q)}&curr={currency}&hl=tr"


def query_serpapi_round_trip(
    api_key: str,
    origin: str,
    destination: str,
    outbound_date: str,
    return_date: str,
    currency: str = "TRY",
    hl: str = "tr",
    gl: str = "tr",
) -> dict[str, Any] | None:
    params = {
        "engine": "google_flights",
        "departure_id": origin,
        "arrival_id": destination,
        "outbound_date": outbound_date,
        "return_date": return_date,
        "type": 1,  # 1 = Round trip (gidiş-dönüş)
        "currency": currency,
        "hl": hl,
        "gl": gl,
        "api_key": api_key,
    }
    resp = requests.get(SERPAPI_ENDPOINT, params=params, timeout=30)
    resp.raise_for_status()
    payload = resp.json()

    if payload.get("error"):
        print(f"[WARN] SerpApi hatası ({origin}->{destination}): {payload['error']}")
        return None

    flights = (payload.get("best_flights") or []) + (payload.get("other_flights") or [])
    if not flights:
        return None

    # Fiyata göre en ucuzu seç
    priced = [f for f in flights if isinstance(f.get("price"), (int, float))]
    if not priced:
        return None
    priced.sort(key=lambda x: x["price"])
    cheapest = priced[0]

    legs = cheapest.get("flights") or []
    airline_names = list(dict.fromkeys([leg.get("airline", "Bilinmiyor") for leg in legs if leg.get("airline")]))
    stops = max(0, len(legs) - 1) if legs else 0
    total_duration_min = cheapest.get("total_duration") or 0

    return {
        "price": int(round(cheapest["price"])),
        "currency": currency,
        "airlines": ", ".join(airline_names) if airline_names else "Çoklu Havayolu",
        "stops": stops,
        "duration_min": total_duration_min,
        "outbound_date": outbound_date,
        "return_date": return_date,
        "google_flights_url": (payload.get("search_metadata") or {}).get("google_flights_url")
        or build_google_flights_url(origin, destination, outbound_date, return_date, currency),
    }


def send_telegram_message(bot_token: str, chat_id: str, text_html: str) -> bool:
    if not bot_token or not chat_id:
        print("[INFO] Telegram bilgileri tanımlı değil, mesaj atlandı.")
        return False
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    resp = requests.post(
        url,
        json={
            "chat_id": chat_id,
            "text": text_html,
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        },
        timeout=20,
    )
    if resp.status_code != 200:
        print(f"[WARN] Telegram API hatası ({resp.status_code}): {resp.text}")
        return False
    return True


def format_try(val: int) -> str:
    return f"{val:,}".replace(",", ".") + " TL"


def main() -> int:
    parser = argparse.ArgumentParser(description="Uçuş fiyatı tarayıcı ve Telegram bildirici")
    parser.add_argument("--dry-run", action="store_true", help="API çağrısı yapmadan yapılandırmayı test eder")
    args = parser.parse_args()

    config = load_json(CONFIG_PATH, {})
    routes = [r for r in config.get("routes", []) if r.get("active", True)]
    if not routes:
        print("[INFO] config.json içinde aktif rota bulunamadı.")
        return 0

    currency = config.get("currency", "TRY")
    hl = config.get("hl", "tr")
    gl = config.get("gl", "tr")
    only_deal_or_drop = bool(config.get("send_only_on_deal_or_drop", True))
    min_drop_try = int(config.get("min_drop_try", 300))

    if args.dry_run:
        print(f"[DRY-RUN] {len(routes)} aktif rota doğrulandı:")
        for r in routes:
            windows = pick_check_windows(r["date_start"], r["date_end"], r["trip_days"], max_windows=1)
            print(f"  - {r['label']}: {r['origin']} -> {r['destination']} | Hedef: {r['max_price_try']} {currency} | Tarih: {windows}")
        return 0

    api_key = os.environ.get("SERPAPI_KEY", "").strip()
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

    if not api_key:
        print("[ERROR] SERPAPI_KEY environment variable eksik. GitHub Secrets bölümünden ekleyin.")
        return 1

    history = load_json(HISTORY_PATH, {"last_prices": {}, "snapshots": []})
    last_prices: dict[str, int] = history.get("last_prices", {})
    now_iso = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()

    results: list[dict[str, Any]] = []
    alerts_to_send: list[str] = []

    for r in routes:
        route_id = r["id"]
        windows = pick_check_windows(r["date_start"], r["date_end"], r["trip_days"], max_windows=1)
        if not windows:
            continue
        dep, ret = windows[0]
        print(f"[CHECK] {r['origin']} -> {r['destination']} ({dep} / {ret})")

        try:
            offer = query_serpapi_round_trip(
                api_key=api_key,
                origin=r["origin"],
                destination=r["destination"],
                outbound_date=dep,
                return_date=ret,
                currency=currency,
                hl=hl,
                gl=gl,
            )
        except Exception as exc:
            print(f"[ERROR] {route_id} sorgusunda hata: {exc}")
            continue

        if not offer:
            print(f"[INFO] {route_id} için uygun uçuş bulunamadı.")
            continue

        price = offer["price"]
        max_price = int(r.get("max_price_try", 999999))
        prev_price = last_prices.get(route_id)
        is_below_target = price <= max_price
        price_drop = (prev_price - price) if (prev_price is not None and price < prev_price) else 0
        is_significant_drop = price_drop >= min_drop_try

        entry = {
            "id": route_id,
            "label": r.get("label", f"{r['origin']} - {r['destination']}"),
            "origin": r["origin"],
            "destination": r["destination"],
            "trip_days": r["trip_days"],
            "max_price_try": max_price,
            "is_below_target": is_below_target,
            "prev_price": prev_price,
            "price_drop": price_drop,
            "checked_at": now_iso,
            **offer,
        }
        results.append(entry)
        last_prices[route_id] = price

        should_notify = (is_below_target or is_significant_drop) if only_deal_or_drop else True
        if should_notify:
            stop_txt = "Direkt" if offer["stops"] == 0 else f"{offer['stops']} aktarmalı"
            badge = "HEDEF ALTI FIRSAT!" if is_below_target else ("FİYAT DÜŞTÜ!" if is_significant_drop else "GÜNCEL FİYAT")
            drop_line = f"\nÖnceki fiyata göre: <b>-{format_try(price_drop)}</b>" if price_drop > 0 else ""
            msg = (
                f"<b>{badge}</b>\n"
                f"<b>{entry['label']}</b> ({entry['origin']} ⇄ {entry['destination']})\n"
                f"Tarih: {dep} → {ret} ({entry['trip_days']} gün)\n"
                f"Havayolu: {offer['airlines']} ({stop_txt})\n"
                f"Fiyat: <b>{format_try(price)}</b> (Hedef: {format_try(max_price)}){drop_line}\n"
                f"<a href=\"{offer['google_flights_url']}\">Canlı Fiyatı Aç &amp; Bilet Al</a>"
            )
            alerts_to_send.append(msg)

    save_json(
        RESULTS_PATH,
        {
            "updated_at": now_iso,
            "currency": currency,
            "status": "ok",
            "results": sorted(results, key=lambda x: x["price"]),
        },
    )

    snapshots = history.get("snapshots", [])
    snapshots.append(
        {
            "at": now_iso,
            "prices": {item["id"]: item["price"] for item in results},
        }
    )
    history["last_prices"] = last_prices
    history["snapshots"] = snapshots[-60:]  # Son 60 taramayı sakla
    save_json(HISTORY_PATH, history)

    if alerts_to_send:
        combined = "\n\n".join(alerts_to_send)
        sent = send_telegram_message(tg_token, tg_chat_id, combined)
        print(f"[INFO] Telegram bildirim durumu: {'gönderildi' if sent else 'atlandı/hata'}")
    else:
        print("[INFO] Hedef altı veya belirgin düşüş olmadığı için Telegram mesajı gönderilmedi.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
