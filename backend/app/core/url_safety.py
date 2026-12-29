import ipaddress
import socket
from typing import Iterable, Optional
from urllib.parse import urlparse


def validate_outbound_url(
    url: str,
    *,
    allowed_hosts: Optional[Iterable[str]] = None,
    allow_subdomains: bool = False,
) -> str:
    """Validate an outbound HTTP(S) URL against SSRF targets and optional host allowlists."""
    cleaned = (url or "").strip()
    if not cleaned:
        raise ValueError("URL cannot be empty.")

    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise ValueError("Only http:// and https:// URLs are allowed.")
    if parsed.username or parsed.password:
        raise ValueError("Credentials in URLs are not allowed.")

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("URL must include a valid hostname.")

    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Local or internal hostnames are not allowed.")

    if allowed_hosts is not None:
        normalized_allowed = [h.strip().lower().rstrip(".") for h in allowed_hosts if h and h.strip()]
        if not any(
            host == allowed or (allow_subdomains and host.endswith(f".{allowed}"))
            for allowed in normalized_allowed
        ):
            allowed_disp = ", ".join(normalized_allowed)
            raise ValueError(f"URL host '{host}' is not allowed (expected: {allowed_disp}).")

    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        if not ip_obj.is_global:
            raise ValueError("Private, loopback, or reserved IP addresses are not allowed.")
        return cleaned

    port = parsed.port or (443 if scheme == "https" else 80)
    try:
        addr_infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        for info in addr_infos:
            raw_addr = info[4][0]
            # Strip IPv6 scope ID if present (e.g. fe80::1%eth0)
            addr = raw_addr.split("%", 1)[0]
            try:
                resolved_ip = ipaddress.ip_address(addr)
            except ValueError:
                continue
            if not resolved_ip.is_global:
                raise ValueError("URL resolves to a private, loopback, or reserved IP address.")
    except socket.gaierror:
        # Offline/sandbox environments may not have DNS; host allowlists & IP literals already ran.
        pass

    return cleaned


_TAILSCALE_CGNAT = ipaddress.ip_network("100.64.0.0/10")


def validate_local_llm_url(url: str) -> str:
    """Validate an internal/loopback/LAN/Tailscale HTTP(S) URL for local LLM/TTS servers (rejects public/metadata hosts)."""
    cleaned = (url or "").strip().rstrip("/")
    if not cleaned:
        raise ValueError("Local LLM server URL cannot be empty.")

    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise ValueError("Only http:// and https:// URLs are allowed for local LLM servers.")
    if parsed.username or parsed.password:
        raise ValueError("Credentials in local LLM server URLs are not allowed.")

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("Local LLM server URL must include a valid hostname or IP.")

    if host in ("localhost", "localhost.localdomain") or host.endswith((".localhost", ".local")):
        return cleaned

    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        raise ValueError(
            "Local LLM server URL must use localhost, a private LAN/Tailscale IP (10.x / 100.64-127.x / 172.16-31.x / 192.168.x), or a .local hostname."
        )

    if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
        raise ValueError("Link-local, multicast, or unspecified IP addresses are not allowed.")
    if not (ip_obj.is_loopback or ip_obj.is_private or ip_obj in _TAILSCALE_CGNAT):
        raise ValueError("Public IP addresses are not allowed for Local LLM servers.")

    return cleaned
