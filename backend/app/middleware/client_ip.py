"""Normalize client addresses at the WSGI boundary using explicit proxy trust."""
from __future__ import annotations

import ipaddress
import json

from flask import current_app, request
from werkzeug.middleware.proxy_fix import ProxyFix

# Cloudflare's published edge ranges, checked 2026-11-27. Explicitly opt in
# with CLOUDFLARE_PROXY_IPS; local reverse proxies belong in TRUSTED_PROXY_IPS.
_CF_RANGES_TEXT = (
    "173.245.48.0/20,103.21.244.0/22,103.22.200.0/22,103.31.4.0/22,"
    "141.101.64.0/18,108.162.192.0/18,190.93.240.0/20,188.114.96.0/20,"
    "197.234.240.0/22,198.41.128.0/17,162.158.0.0/15,104.16.0.0/13,"
    "104.24.0.0/14,172.64.0.0/13,131.0.72.0/22,2400:cb00::/32,"
    "2606:4700::/32,2803:f800::/32,2405:b500::/32,2405:8100::/32,"
    "2a06:98c0::/29,2c0f:f248::/32"
)
_CF_RANGES = tuple(ipaddress.ip_network(value) for value in _CF_RANGES_TEXT.split(","))


def normalize_public_ip(value: str | None) -> str | None:
    try:
        # Scope identifiers are interface-local and have no public meaning.
        if "%" in str(value or ""):
            return None
        address = ipaddress.ip_address(str(value or "").strip())
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        if not address.is_global or address.is_multicast or address.is_unspecified:
            return None
        return str(address)
    except ValueError:
        return None


def _networks(value):
    networks = tuple(ipaddress.ip_network(part.strip(), strict=False)
                     for part in str(value or "").split(",") if part.strip())
    if any(network.prefixlen == 0 for network in networks):
        raise ValueError("TRUSTED_PROXY_IPS must contain specific proxy IPs or CIDRs, not all addresses")
    return networks


def _trusted(value, networks):
    try:
        address = ipaddress.ip_address(str(value or ""))
        return any(address in network for network in networks)
    except ValueError:
        return False


class TrustedProxyFix:
    """Use ProxyFix only for verified peers and the configured trusted suffix.

    Host, scheme, port and prefix headers are outside this IP-only policy.
    Never choose the leftmost value or fall back to another header on failure.
    """

    def __init__(self, app, config):
        self.app = app
        self.hops = int(config.get("TRUSTED_PROXY_HOPS", 0))
        self.networks = _networks(config.get("TRUSTED_PROXY_IPS", ""))
        self.cloudflare = _networks(config.get("CLOUDFLARE_PROXY_IPS", ""))
        if any(not any(network.version == official.version and network.subnet_of(official)
                       for official in _CF_RANGES) for network in self.cloudflare):
            raise ValueError("CLOUDFLARE_PROXY_IPS must contain published Cloudflare edge ranges only")
        self.networks += self.cloudflare
        self.real_ip = bool(config.get("TRUSTED_PROXY_USE_X_REAL_IP", False))
        self.proto_hops = int(config.get("TRUSTED_PROXY_PROTO_HOPS", 0))
        if not 0 <= self.proto_hops <= 16:
            raise ValueError("TRUSTED_PROXY_PROTO_HOPS must be between 0 and 16")
        if not 0 <= self.hops <= 16:
            raise ValueError("TRUSTED_PROXY_HOPS must be between 0 and 16")
        if (self.hops or self.proto_hops) and not self.networks:
            raise ValueError("TRUSTED_PROXY_IPS is required when proxy trust is enabled")
        if self.real_ip and self.hops != 1:
            raise ValueError("X-Real-IP fallback requires exactly one trusted proxy")
        self.scheme_fixed = ProxyFix(app, x_for=0, x_proto=self.proto_hops, x_host=0, x_port=0, x_prefix=0)
        self.fixed = ProxyFix(self.scheme_fixed, x_for=self.hops, x_proto=0, x_host=0, x_port=0, x_prefix=0)

    def __call__(self, environ, start_response):
        peer = environ.get("REMOTE_ADDR")
        # Request-local evidence for the authenticated diagnostic endpoint.
        # Do not persist headers, cookies, or credentials in logs.
        environ["moneda.proxy_peer"] = peer
        environ["moneda.forwarded_for"] = str(environ.get("HTTP_X_FORWARDED_FOR", ""))[:4096]
        environ["moneda.real_ip"] = str(environ.get("HTTP_X_REAL_IP", ""))[:128]
        environ["moneda.proxy_peer_trusted"] = _trusted(peer, self.networks)
        environ["moneda.ip_source"] = "remote_addr"
        if not _trusted(peer, self.networks):
            return self.app(environ, start_response)
        protocols = str(environ.get("HTTP_X_FORWARDED_PROTO", "")).split(",")
        if self.proto_hops and len(protocols) >= self.proto_hops:
            selected_protocol = protocols[-self.proto_hops].strip().lower()
            if selected_protocol not in {"http", "https"}:
                environ.pop("HTTP_X_FORWARDED_PROTO", None)
        # A known proxy is never itself a public client, including when its
        # forwarded header is absent, malformed, or shorter than configured.
        raw = environ.get("HTTP_X_FORWARDED_FOR", "")
        source = "X-Forwarded-For"
        if not raw and self.real_ip:
            raw = environ.get("HTTP_X_REAL_IP", "")
            source = "X-Real-IP"
        cf_value = environ.get("HTTP_CF_CONNECTING_IP", "")
        direct_cf = _trusted(peer, self.cloudflare)
        if direct_cf and self.hops == 1 and cf_value:
            raw, source = cf_value, "CF-Connecting-IP"
        parts = [part.strip() for part in raw.split(",")]
        valid = self.hops > 0 and len(parts) >= self.hops and len(raw) <= 4096
        suffix = parts[-self.hops:] if valid else []
        try:
            valid = valid and all("%" not in part and ipaddress.ip_address(part) for part in suffix)
        except ValueError:
            valid = False
        valid = valid and all(_trusted(part, self.networks) for part in suffix[1:])
        # Behind local proxies, the verified suffix must itself prove that a
        # Cloudflare edge was traversed. A CF header alone is never evidence.
        if valid and cf_value and (direct_cf or any(_trusted(part, self.cloudflare) for part in suffix[1:])):
            suffix[0] = cf_value.strip()
            source = "CF-Connecting-IP"
        if valid:
            valid = normalize_public_ip(suffix[0]) is not None and not _trusted(suffix[0], self.networks)
        if not valid:
            environ["REMOTE_ADDR"] = ""
            environ["moneda.ip_source"] = "unavailable"
            return self.scheme_fixed(environ, start_response)
        # Feed only the verified suffix to Werkzeug. Caller-supplied prefixes
        # cannot affect either request.remote_addr or downstream IP consumers.
        environ["HTTP_X_FORWARDED_FOR"] = ", ".join(suffix)
        environ["moneda.ip_source"] = source
        return self.fixed(environ, start_response)


def get_client_ip(req=None) -> str | None:
    """Return only the verified public Flask request address (IPv4 or IPv6)."""
    req = req if req is not None else request
    value = normalize_public_ip(req.remote_addr)
    if value and _trusted(value, _networks(current_app.config.get("TRUSTED_PROXY_IPS", "")) +
                         _networks(current_app.config.get("CLOUDFLARE_PROXY_IPS", ""))):
        return None
    return value


def proxy_diagnostics() -> dict:
    """Numeric addresses only, for a Superadmin checking production ingress."""
    def address(value):
        try:
            return str(ipaddress.ip_address(str(value))) if "%" not in str(value) else None
        except ValueError:
            return None
    peer = address(request.environ.get("moneda.proxy_peer", request.remote_addr))
    parsed_peer = ipaddress.ip_address(peer) if peer else None
    connection_kind = ("unavailable" if parsed_peer is None else "loopback" if parsed_peer.is_loopback
                       else "public" if normalize_public_ip(peer) else "private" if parsed_peer.is_private
                       else "non_public")
    return {
        "ip_address": get_client_ip(),
        "socket_peer": peer,
        "connection_ip_kind": connection_kind,
        "forwarded_headers_present": {name: name in request.headers for name in
                                      ("X-Forwarded-For", "X-Real-IP", "CF-Connecting-IP")},
        "peer_trusted": bool(request.environ.get("moneda.proxy_peer_trusted")),
        "source": request.environ.get("moneda.ip_source", "remote_addr"),
        "forwarded_for": [address(part.strip()) for part in request.environ.get("moneda.forwarded_for", "").split(",") if part.strip()],
        "real_ip": address(request.environ.get("moneda.real_ip")),
        "cf_connecting_ip": address(request.headers.get("CF-Connecting-IP", "")[:128]),
        "request_remote_addr": address(request.remote_addr),
        "access_route": [address(part) for part in list(request.access_route)[:16]],
        "processed_forwarded_for": [address(part.strip()) for part in
                                    request.headers.get("X-Forwarded-For", "")[:4096].split(",")[:16] if part.strip()],
        "trusted_proxy_hops": int(current_app.config.get("TRUSTED_PROXY_HOPS", 0)),
        "trusted_protocol_hops": int(current_app.config.get("TRUSTED_PROXY_PROTO_HOPS", 0)),
        "x_real_ip_enabled": bool(current_app.config.get("TRUSTED_PROXY_USE_X_REAL_IP", False)),
    }


def log_ip_capture(*, stored: bool, stage: str) -> None:
    """Authentication-only diagnostics: numeric addresses, never raw headers."""
    details = proxy_diagnostics()
    reason = "resolved"
    if not details["ip_address"]:
        reason = "non_public_peer"
        if details["peer_trusted"]:
            reason = "ip_forwarding_disabled" if not details["trusted_proxy_hops"] else "forwarded_chain_invalid_or_missing"
        elif request.headers.get("X-Forwarded-For") or request.headers.get("X-Real-IP") or request.headers.get("CF-Connecting-IP"):
            reason = "untrusted_forwarding_peer"
    current_app.logger.info("client_ip_diagnostic %s", json.dumps({
        "stage": stage, "raw_remote_addr": details["socket_peer"],
        "trusted_proxy": details["peer_trusted"], "source": details["source"],
        "resolved_client_ip": details["ip_address"], "stored": stored,
        "reason": reason, "trusted_proxy_hops": details["trusted_proxy_hops"],
        "connection_ip_kind": details["connection_ip_kind"],
        "forwarded_headers_present": details["forwarded_headers_present"],
        "forwarded_for": details["forwarded_for"][:16], "real_ip": details["real_ip"],
        "cf_connecting_ip": details["cf_connecting_ip"],
        "request_remote_addr": details["request_remote_addr"], "access_route": details["access_route"],
        "processed_forwarded_for": details["processed_forwarded_for"],
        "trusted_protocol_hops": details["trusted_protocol_hops"],
    }, sort_keys=True))
