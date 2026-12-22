#!/usr/bin/env python3
"""Daily checker for Epic's short-lived (Mystery Game) free-game promotion.

Uses Epic's public Store catalog endpoint and Gmail SMTP. No third-party
Python dependencies are required.
"""
from __future__ import annotations

import html
import json
import os
import smtplib
import ssl
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

MOSCOW = ZoneInfo("Europe/Moscow")
API_URL = "https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions"
COUNTRY = os.getenv("EPIC_COUNTRY", "RU").upper()
LOCALE = os.getenv("EPIC_LOCALE", "ru-RU")
DAILY_MIN = timedelta(hours=18)
DAILY_MAX = timedelta(hours=30)


@dataclass(frozen=True)
class DailyGame:
    title: str
    description: str
    url: str
    starts_at: datetime
    ends_at: datetime


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def iter_current_free_offers(element: dict[str, Any], now: datetime):
    """Yield active zero-price promotional windows for one catalog element."""
    promotions = element.get("promotions") or {}
    groups = promotions.get("promotionalOffers") or []
    for group in groups:
        for offer in (group or {}).get("promotionalOffers") or []:
            discount = (offer.get("discountSetting") or {}).get("discountPercentage")
            if discount != 0:
                continue
            starts_at = parse_date(offer.get("startDate"))
            ends_at = parse_date(offer.get("endDate"))
            if not starts_at or not ends_at:
                continue
            if starts_at <= now < ends_at:
                yield starts_at, ends_at


def game_url(element: dict[str, Any]) -> str:
    mappings = element.get("offerMappings") or []
    if not mappings:
        catalog_ns = element.get("catalogNs") or {}
        mappings = catalog_ns.get("mappings") or []
    slug = mappings[0].get("pageSlug") if mappings else ""
    slug = slug or element.get("productSlug") or element.get("urlSlug") or ""
    if slug.startswith(("http://", "https://")):
        return slug
    if slug:
        return "https://store.epicgames.com/" + LOCALE.split("-")[0] + "/p/" + slug
    offer_id = element.get("id")
    namespace = element.get("namespace")
    if offer_id and namespace:
        return "https://store.epicgames.com/purchase?offers=1-" + str(namespace) + "-" + str(offer_id)
    return "https://store.epicgames.com/" + LOCALE.split("-")[0] + "/free-games"


def find_daily_game(elements: list[dict[str, Any]], now: datetime) -> DailyGame | None:
    """Pick the newest active 18-30 hour BASE_GAME promotion, never weekly offers."""
    candidates: list[DailyGame] = []
    for element in elements:
        # Explicitly exclude DLC, add-ons, bundles and other non-base offers.
        if str(element.get("offerType", "")).upper() != "BASE_GAME":
            continue
        for starts_at, ends_at in iter_current_free_offers(element, now):
            duration = ends_at - starts_at
            if not (DAILY_MIN <= duration <= DAILY_MAX):
                continue
            title = (element.get("title") or "").strip()
            if not title:
                continue
            candidates.append(
                DailyGame(
                    title=title,
                    description=(element.get("description") or "").strip(),
                    url=game_url(element),
                    starts_at=starts_at,
                    ends_at=ends_at,
                )
            )

    if not candidates:
        return None

    newest_start = max(game.starts_at for game in candidates)
    newest = [game for game in candidates if game.starts_at == newest_start]
    # Mystery Games are normally single titles. If the catalog returns
    # multiple titles for the same daily window, choose one deterministically.
    return sorted(
        newest,
        key=lambda game: (
            abs((game.ends_at - game.starts_at) - timedelta(hours=24)),
            game.title.casefold(),
        ),
    )[0]


def fetch_catalog() -> list[dict[str, Any]]:
    url = (
        API_URL
        + "?locale=" + LOCALE
        + "&country=" + COUNTRY
        + "&allowCountries=" + COUNTRY
    )
    request = Request(
        url,
        headers={
            "User-Agent": "EpicGiveawayAgent/1.0 (+daily email notifier)",
            "Accept": "application/json",
        },
    )
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            with urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
            elements = (
                payload.get("data", {})
                .get("Catalog", {})
                .get("searchStore", {})
                .get("elements", [])
            )
            if not isinstance(elements, list):
                raise ValueError("Epic API returned an unexpected catalog format")
            return elements
        except (HTTPError, URLError, TimeoutError, ValueError) as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(2 ** attempt)
    raise RuntimeError(f"Не удалось получить каталог Epic Games: {last_error}")


def required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Не задан секрет GitHub Actions: {name}")
    return value


def recipients() -> list[str]:
    values = [
        address.strip()
        for address in required_env("MAIL_TO").replace(";", ",").split(",")
        if address.strip()
    ]
    if not values:
        raise RuntimeError("MAIL_TO не содержит адресов получателей")
    return values


def send_email(subject: str, plain_body: str, html_body: str) -> None:
    message = EmailMessage()
    sender = required_env("SMTP_USER")
    message["From"] = sender
    message["To"] = ", ".join(recipients())
    message["Subject"] = subject
    message.set_content(plain_body)
    message.add_alternative(html_body, subtype="html")

    host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    port = int(os.getenv("SMTP_PORT", "587"))
    security = os.getenv("SMTP_SECURITY", "starttls").strip().lower()
    password = required_env("SMTP_PASSWORD")
    context = ssl.create_default_context()
    if security not in {"ssl", "starttls"}:
        raise RuntimeError("SMTP_SECURITY должен быть ssl или starttls")
    last_error: Exception | None = None

    for attempt in range(3):
        try:
            if security == "ssl":
                with smtplib.SMTP_SSL(host, port, context=context, timeout=30) as smtp:
                    smtp.login(sender, password)
                    smtp.send_message(message)
            else:
                with smtplib.SMTP(host, port, timeout=30) as smtp:
                    smtp.ehlo()
                    smtp.starttls(context=context)
                    smtp.ehlo()
                    smtp.login(sender, password)
                    smtp.send_message(message)
            print(f"Email sent: {subject}")
            return
        except (OSError, smtplib.SMTPException) as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"Не удалось отправить письмо через SMTP: {last_error}")


def build_game_email(game: DailyGame, checked_at: datetime) -> tuple[str, str, str]:
    deadline = game.ends_at.astimezone(MOSCOW).strftime("%d.%m.%Y в %H:%M МСК")
    checked = checked_at.astimezone(MOSCOW).strftime("%d.%m.%Y в %H:%M МСК")
    subject = f"Ежедневная раздача Epic Games — {game.title}"
    description = game.description or "Описание в каталоге Epic не указано."
    plain = (
        "Ежедневная суточная раздача Epic Games Store\n\n"
        f"{game.title}\n\n{description}\n\n"
        f"Забрать до: {deadline}\n"
        f"Регион проверки: {COUNTRY}.\n"
        f"Проверено: {checked}\n"
        f"Страница игры: {game.url}\n\n"
        "Включена одна активная игра с промо-окном около 24 часов. "
        "Недельные предложения, DLC, наборы и Epic Extras исключены."
    )
    safe_title = html.escape(game.title)
    safe_description = html.escape(description)
    safe_url = html.escape(game.url, quote=True)
    rich = (
        "<h2>Ежедневная суточная раздача Epic Games Store</h2>"
        f"<h3>{safe_title}</h3>"
        f"<p>{safe_description}</p>"
        f"<p><b>Забрать до:</b> {html.escape(deadline)}<br>"
        f"<b>Регион проверки:</b> {html.escape(COUNTRY)}<br>"
        f"<b>Проверено:</b> {html.escape(checked)}</p>"
        f'<p><a href="{safe_url}">Открыть игру в Epic Games Store</a></p>'
        "<p>Включена одна суточная игра. Недельные предложения, DLC, наборы "
        "и Epic Extras исключены.</p>"
    )
    return subject, plain, rich


def build_no_game_email(checked_at: datetime) -> tuple[str, str, str]:
    checked = checked_at.astimezone(MOSCOW).strftime("%d.%m.%Y в %H:%M МСК")
    subject = "Epic Games — сегодня не найдена новая суточная раздача"
    plain = (
        "На момент проверки не найдена отдельная активная бесплатная "
        "Mystery Game с промо-окном около 24 часов.\n\n"
        f"Регион проверки: {COUNTRY}.\nПроверено: {checked}.\n\n"
        "Недельные раздачи, DLC, наборы и Epic Extras намеренно не включены."
    )
    rich = (
        "<h2>Новая суточная раздача не найдена</h2>"
        "<p>На момент проверки нет отдельной активной бесплатной Mystery Game "
        "с промо-окном около 24 часов.</p>"
        f"<p><b>Регион проверки:</b> {html.escape(COUNTRY)}<br>"
        f"<b>Проверено:</b> {html.escape(checked)}</p>"
        "<p>Недельные раздачи, DLC, наборы и Epic Extras исключены.</p>"
    )
    return subject, plain, rich


def main() -> int:
    checked_at = datetime.now(timezone.utc)
    try:
        elements = fetch_catalog()
        game = find_daily_game(elements, checked_at)
        email = (
            build_game_email(game, checked_at)
            if game
            else build_no_game_email(checked_at)
        )
        send_email(*email)
        print("Check completed successfully.")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        # Still try to notify the owner if the API check failed.
        try:
            checked = checked_at.astimezone(MOSCOW).strftime("%d.%m.%Y в %H:%M МСК")
            subject = "Epic Games — ошибка ежедневной проверки"
            detail = str(exc)
            plain = (
                "Не удалось надёжно проверить ежедневную раздачу Epic Games.\n\n"
                f"Время проверки: {checked}\nПричина: {detail}\n\n"
                "Игра не была придумана или указана без проверки."
            )
            rich = (
                "<h2>Не удалось проверить раздачу Epic Games</h2>"
                f"<p>Время проверки: {html.escape(checked)}</p>"
                f"<p>Причина: {html.escape(detail)}</p>"
                "<p>Игра не была придумана или указана без проверки.</p>"
            )
            send_email(subject, plain, rich)
        except Exception as mail_error:
            print(f"Could not send failure notification: {mail_error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
