"""SSRF-safe URL validation and connection-time DNS pinning helpers."""

import ipaddress
import socket
from typing import Any, List, Optional, Tuple, Union
from urllib.parse import urljoin, urlsplit

_BLOCKED_EXACT_HOSTS = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        "metadata",
        "metadata.google.internal",
        "metadata.goog",
        "instance-data",
        "broadcasthost",
    }
)

_BLOCKED_HOST_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".localdomain",
    ".home.arpa",
    ".arpa",
    ".intranet",
    ".corp",
    ".lan",
)

_CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")
_IPV4_BENCHMARK_NET = ipaddress.ip_network("198.18.0.0/15")
_NAT64_WELL_KNOWN_NET = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL_NET = ipaddress.ip_network("64:ff9b:1::/48")


class SSRFBlockedError(ValueError):
    """Raised when a URL or resolved socket points to a non-public, internal, or metadata host."""


def _is_public_ip(ip_obj: Union[ipaddress.IPv4Address, ipaddress.IPv6Address]) -> bool:
    """Return True only if ip_obj and any embedded/mapped IPv4 addresses are globally routable."""
    if isinstance(ip_obj, ipaddress.IPv6Address):
        if ip_obj.ipv4_mapped is not None and not _is_public_ip(ip_obj.ipv4_mapped):
            return False
        if ip_obj.sixtofour is not None and not _is_public_ip(ip_obj.sixtofour):
            return False
        if ip_obj.teredo is not None:
            server_ip, client_ip = ip_obj.teredo
            if not _is_public_ip(server_ip) or not _is_public_ip(client_ip):
                return False
        if ip_obj in _NAT64_WELL_KNOWN_NET or ip_obj in _NAT64_LOCAL_NET:
            embedded_v4 = ipaddress.IPv4Address(int(ip_obj) & 0xFFFFFFFF)
            if not _is_public_ip(embedded_v4):
                return False

    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    ):
        return False

    if isinstance(ip_obj, ipaddress.IPv4Address):
        if ip_obj in _CGNAT_NETWORK or ip_obj in _IPV4_BENCHMARK_NET:
            return False

    return True


def _try_parse_ip_literal(hostname: str) -> Union[ipaddress.IPv4Address, ipaddress.IPv6Address, None]:
    """Parse standard IPv4/IPv6 literals and alternative IPv4 encodings (int/hex/octal)."""
    clean = hostname.strip("[]")
    try:
        return ipaddress.ip_address(clean)
    except ValueError:
        pass

    try:
        packed = socket.inet_aton(clean)
        return ipaddress.IPv4Address(packed)
    except OSError:
        return None


def _validate_hostname_static(hostname: str) -> Union[ipaddress.IPv4Address, ipaddress.IPv6Address, None]:
    """Enforce static host, suffix, bare-label, and IP-literal public destination rules."""
    cleaned = (hostname or "").strip().lower().rstrip(".")
    if not cleaned:
        raise SSRFBlockedError("Missing hostname in URL.")

    if cleaned in _BLOCKED_EXACT_HOSTS or any(
        cleaned.endswith(suffix) for suffix in _BLOCKED_HOST_SUFFIXES
    ):
        raise SSRFBlockedError(f"Blocked internal or restricted hostname: {cleaned!r}")

    ip_literal = _try_parse_ip_literal(cleaned)
    if ip_literal is not None:
        if not _is_public_ip(ip_literal):
            raise SSRFBlockedError(
                f"Blocked non-public IP destination in URL: {cleaned!r}"
            )
        return ip_literal

    if "." not in cleaned:
        raise SSRFBlockedError(f"Single-label internal hostname is not allowed: {cleaned!r}")

    return None


def resolve_and_validate_public_addresses(
    hostname: str,
    port: int,
    *,
    family: int = socket.AF_UNSPEC,
) -> List[Tuple[int, int, int, str, Any]]:
    """Resolve DNS once and verify EVERY returned address is globally routable."""
    _validate_hostname_static(hostname)
    clean_host = hostname.strip("[]")
    addr_infos = socket.getaddrinfo(clean_host, port, family, socket.SOCK_STREAM)
    if not addr_infos:
        raise SSRFBlockedError(f"DNS returned no addresses for {clean_host!r}.")

    for info in addr_infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        addr_str = str(sockaddr[0]).split("%", 1)[0]
        try:
            resolved_ip = ipaddress.ip_address(addr_str)
        except ValueError as exc:
            raise SSRFBlockedError(
                f"Unrecognized resolved address for host {clean_host!r}."
            ) from exc
        if not _is_public_ip(resolved_ip):
            raise SSRFBlockedError(
                f"Hostname {clean_host!r} resolves to a non-public IP address."
            )

    return list(addr_infos)


def safe_create_connection(
    address: Tuple[str, int],
    timeout: Any = socket._GLOBAL_DEFAULT_TIMEOUT,
    source_address: Optional[Tuple[str, int]] = None,
    socket_options: Optional[Any] = None,
    family: int = socket.AF_UNSPEC,
) -> socket.socket:
    """Resolve DNS once, verify public IPs, and connect directly to validated sockaddr tuples.

    Prevents DNS-rebinding TOCTOU by never resolving DNS a second time between
    validation and TCP `socket.connect()`, while leaving the caller's original
    TLS hostname untouched for SNI and X.509 certificate verification.
    """
    host, port = address
    clean_host = host[1:-1] if host.startswith("[") and host.endswith("]") else host
    addr_infos = resolve_and_validate_public_addresses(clean_host, int(port), family=family)

    last_err: Optional[OSError] = None
    for af, socktype, proto, _canonname, sockaddr in addr_infos:
        sock: Optional[socket.socket] = None
        try:
            sock = socket.socket(af, socktype, proto)
            if socket_options:
                for opt in socket_options:
                    sock.setsockopt(*opt)
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT and timeout is not None:
                sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sockaddr)
            return sock
        except OSError as exc:
            last_err = exc
            if sock is not None:
                sock.close()

    if last_err is not None:
        raise last_err
    raise OSError(f"Failed to connect to resolved addresses for {clean_host!r}")


def validate_public_http_url(
    url: str,
    *,
    base_url: str | None = None,
    resolve_dns: bool = True,
    require_resolvable_dns: bool = False,
) -> str:
    """Validate that a URL targets a public http(s) host without private/metadata SSRF exposure."""
    raw = (url or "").strip()
    if not raw:
        raise SSRFBlockedError("URL must not be empty.")

    resolved = urljoin(base_url, raw) if base_url else raw
    parts = urlsplit(resolved)
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not parts.netloc:
        raise SSRFBlockedError(f"Unsupported or incomplete URL scheme for {resolved!r}.")

    if parts.username is not None or parts.password is not None:
        raise SSRFBlockedError("Embedded URL credentials are not allowed.")

    hostname = (parts.hostname or "").strip().lower().rstrip(".")
    ip_literal = _validate_hostname_static(hostname)
    if ip_literal is not None:
        return resolved

    if resolve_dns:
        port = parts.port or (443 if scheme == "https" else 80)
        try:
            resolve_and_validate_public_addresses(hostname, port)
        except socket.gaierror as exc:
            if require_resolvable_dns:
                raise SSRFBlockedError(
                    f"Unable to resolve public hostname {hostname!r}."
                ) from exc
            return resolved

    return resolved
