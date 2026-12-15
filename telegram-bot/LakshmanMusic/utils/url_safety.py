"""
Strict URL validation & SSRF safeguard for user-supplied media links.
Allows only public http/https URLs and blocks loopback, private, link-local,
metadata, and local-network targets.
"""

from __future__ import annotations

import ipaddress
import re
from typing import Optional
from urllib.parse import urlparse

_URL_IN_TEXT_RE = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)

_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata.google.internal",
    "metadata",
    "instance-data",
}

_BLOCKED_SUFFIXES = (
    ".local",
    ".localhost",
    ".internal",
    ".lan",
    ".home",
    ".corp",
    ".arpa",
)


def extract_first_url(text: str | None) -> Optional[str]:
    """Extract the first http(s) URL from arbitrary message text."""
    if not text:
        return None
    m = _URL_IN_TEXT_RE.search(str(text).strip())
    if not m:
        return None
    return m.group(0).rstrip(").,;!?'\"")


def _is_blocked_ip(host: str) -> bool:
    clean = host.strip("[]")
    try:
        ip = ipaddress.ip_address(clean)
    except ValueError:
        return False
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def is_safe_public_url(url: str | None) -> bool:
    """Return True only for well-formed public http/https URLs."""
    if not url or not isinstance(url, str):
        return False
    raw = url.strip()
    if len(raw) < 10 or len(raw) > 2048:
        return False
    if any(ch.isspace() for ch in raw):
        return False
    try:
        parsed = urlparse(raw)
    except Exception:
        return False

    if parsed.scheme.lower() not in ("http", "https"):
        return False
    if not parsed.netloc or not parsed.hostname:
        return False
    # Reject embedded credentials in URL (user:pass@host)
    if parsed.username or parsed.password:
        return False

    host = parsed.hostname.lower().rstrip(".")
    if not host or "." not in host:
        # Block bare single-label hostnames (e.g. http://redis, http://localhost)
        # unless it's a valid public IP (which would still be checked below)
        if not _is_valid_public_ip_literal(host):
            return False

    if host in _BLOCKED_HOSTNAMES:
        return False
    if any(host.endswith(sfx) for sfx in _BLOCKED_SUFFIXES):
        return False
    if _is_blocked_ip(host):
        return False

    # Validate port if present
    try:
        port = parsed.port
    except ValueError:
        return False
    if port is not None and port not in (80, 443, 8080, 8443):
        return False

    return True


def _is_valid_public_ip_literal(host: str) -> bool:
    clean = host.strip("[]")
    try:
        ip = ipaddress.ip_address(clean)
    except ValueError:
        return False
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )
