"""Fetch a public page and return its visible text.

Private networks, localhost, and cloud metadata addresses are refused.
Redirects are checked one hop at a time. Page text is data, not instructions.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

MAX_BYTES = 200_000
TIMEOUT = (5, 10)
USER_AGENT = "PackShiftResearch/1.0"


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


def fetch_public_text(url: str) -> dict[str, str]:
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
        text = " ".join(BeautifulSoup(html, "html.parser").get_text(" ", strip=True).split())
        return {"ok": "true", "url": current, "text": text[:20000], "error": ""}
    return {"ok": "false", "url": current, "text": "", "error": "too_many_redirects"}
