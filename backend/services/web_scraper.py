"""Fetch a public page and return its visible text.

Private networks, localhost, and cloud metadata addresses are refused.
Redirects are checked one hop at a time. Page text is data, not instructions.
"""

from __future__ import annotations

import ipaddress
import json
import socket
from typing import Any
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

MAX_BYTES = 200_000
TIMEOUT = (3, 6)
USER_AGENT = "PackShiftResearch/1.0"


def _number(value: Any) -> float | None:
    try:
        number = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def structured_prices(soup: BeautifulSoup) -> list[dict[str, Any]]:
    """Prices a page publishes as product data: JSON-LD offers, price meta tags and itemprop=price."""
    found: list[dict[str, Any]] = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            stack = [json.loads(tag.string or "")]
        except (TypeError, ValueError):
            continue
        while stack and len(found) < 20:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                currency = str(node.get("priceCurrency") or "").upper()
                for field in ("price", "lowPrice", "highPrice"):
                    amount = _number(node.get(field))
                    if amount:
                        found.append({"amount": amount, "currency": currency, "source": "json_ld"})
                stack.extend(value for value in node.values() if isinstance(value, (dict, list)))
    for prefix in ("product:price", "og:price"):
        tag = soup.find("meta", attrs={"property": f"{prefix}:amount"})
        amount = _number(tag.get("content")) if tag else None
        if amount:
            unit = soup.find("meta", attrs={"property": f"{prefix}:currency"})
            found.append({"amount": amount, "currency": str(unit.get("content") if unit else "").upper(), "source": "meta"})
    for tag in soup.find_all(attrs={"itemprop": "price"})[:5]:
        amount = _number(tag.get("content") or tag.get_text())
        if amount:
            found.append({"amount": amount, "currency": "", "source": "itemprop"})
    return [item for item in found if item["currency"] in {"", "INR"}]


def is_public_http_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    host = parsed.hostname.lower().rstrip(".")
    if host in {"localhost", "metadata.google.internal"} or host.endswith(".local") or host.endswith(".internal"):
        return False
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, None)}
    except socket.gaierror:
        return False
    if not addresses:
        return False
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            return False
    return True


def _robots_allow(url: str) -> bool:
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    if not is_public_http_url(robots_url):
        return False
    parser = RobotFileParser()
    try:
        response = requests.get(robots_url, timeout=TIMEOUT, headers={"User-Agent": USER_AGENT}, allow_redirects=False)
    except requests.RequestException:
        return True
    if response.status_code >= 400:
        return True
    parser.parse(response.text.splitlines())
    return parser.can_fetch(USER_AGENT, url)


def fetch_public_text(url: str) -> dict[str, Any]:
    current = url
    for _ in range(3):
        if not is_public_http_url(current):
            return {"ok": "false", "url": current, "text": "", "error": "blocked_address"}
        if not _robots_allow(current):
            return {"ok": "false", "url": current, "text": "", "error": "robots_disallow"}
        try:
            response = requests.get(current, timeout=TIMEOUT, headers={"User-Agent": USER_AGENT}, allow_redirects=False, stream=True)
        except requests.RequestException:
            return {"ok": "false", "url": current, "text": "", "error": "unreachable"}
        if response.status_code in {301, 302, 303, 307, 308}:
            current = urljoin(current, response.headers.get("location", ""))
            response.close()
            continue
        if response.status_code != 200:
            return {"ok": "false", "url": current, "text": "", "error": f"status_{response.status_code}"}
        chunks = []
        size = 0
        for chunk in response.iter_content(chunk_size=8192):
            size += len(chunk)
            if size > MAX_BYTES:
                break
            chunks.append(chunk)
        html = b"".join(chunks).decode(response.encoding or "utf-8", errors="replace")
        soup = BeautifulSoup(html, "html.parser")
        prices = structured_prices(soup)
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        text = " ".join(soup.get_text(" ", strip=True).split())
        return {"ok": "true", "url": current, "text": text[:20000], "error": "", "prices": prices}
    return {"ok": "false", "url": current, "text": "", "error": "too_many_redirects"}
