from __future__ import annotations

import ipaddress
import socket
from hashlib import sha256
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup

from .models import ExtractionStatus, Source

MAX_BYTES = 1_000_000
MAX_REDIRECTS = 3
TIMEOUT = (3.0, 8.0)
ALLOWED_CONTENT_TYPES = {"text/html", "text/plain", "application/xhtml+xml"}


def canonicalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ValueError("Only http and https URLs are accepted")
    host = parts.hostname.lower().rstrip(".")
    port = parts.port
    netloc = host if not port or (parts.scheme == "http" and port == 80) or (parts.scheme == "https" and port == 443) else f"{host}:{port}"
    return urlunsplit((parts.scheme, netloc, parts.path or "/", "", ""))


def _is_private_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        addresses = {item[4][0] for item in infos}
    except socket.gaierror:
        return True
    for addr in addresses:
        ip = ipaddress.ip_address(addr)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
            return True
    return False


def validate_remote_url(url: str) -> str:
    canonical = canonicalize_url(url)
    host = urlsplit(canonical).hostname
    if not host or host in {"localhost", "localhost.localdomain"} or _is_private_host(host):
        raise ValueError("Private, local, loopback, or unresolved destinations are blocked")
    return canonical


def _source_failure(session_id, url: str, code: str, message: str, status: ExtractionStatus = ExtractionStatus.FAILED) -> Source:
    canonical = url
    try:
        canonical = canonicalize_url(url)
    except ValueError:
        pass
    return Source(session_id=session_id, url=url, canonical_url=canonical, extraction_status=status, failure_code=code, failure_message=message)


def fetch_source(session_id, url: str, session: requests.Session | None = None) -> Source:
    try:
        canonical = validate_remote_url(url)
    except ValueError as exc:
        return _source_failure(session_id, url, "blocked_url", str(exc), ExtractionStatus.BLOCKED)
    client = session or requests.Session()
    current = canonical
    response = None
    try:
        for _ in range(MAX_REDIRECTS + 1):
            validate_remote_url(current)
            response = client.get(current, timeout=TIMEOUT, allow_redirects=False, headers={"User-Agent": "FounderValidationRedTeam/0.1"}, stream=True)
            if response.is_redirect:
                location = response.headers.get("Location")
                if not location:
                    return _source_failure(session_id, url, "redirect_missing_location", "Redirect had no Location header", ExtractionStatus.FAILED)
                current = urljoin(current, location)
                continue
            break
        else:
            return _source_failure(session_id, url, "too_many_redirects", "Redirect limit exceeded", ExtractionStatus.FAILED)
        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
        if content_type and content_type not in ALLOWED_CONTENT_TYPES:
            return _source_failure(session_id, url, "unsupported_content_type", content_type, ExtractionStatus.FAILED)
        raw = response.raw.read(MAX_BYTES + 1, decode_content=True)
        if len(raw) > MAX_BYTES:
            return _source_failure(session_id, url, "response_too_large", "Response exceeded size limit", ExtractionStatus.OVERSIZED)
        text = raw.decode(response.encoding or "utf-8", errors="replace")
        soup = BeautifulSoup(text, "html.parser") if "html" in content_type or "xhtml" in content_type else None
        title = soup.title.get_text(" ", strip=True) if soup and soup.title else None
        body = soup.get_text(" ", strip=True) if soup else text.strip()
        if not body:
            return _source_failure(session_id, url, "empty_content", "No readable content", ExtractionStatus.FAILED)
        return Source(session_id=session_id, url=url, canonical_url=canonical, page_title=title, extraction_status=ExtractionStatus.SUCCESS, http_status=response.status_code, content_hash=sha256(body.encode()).hexdigest(), extracted_content=body, content_length=len(body), known_limitations="Retrieved public content; publication metadata may be unavailable.")
    except requests.RequestException as exc:
        return _source_failure(session_id, url, "request_error", str(exc), ExtractionStatus.FAILED)
