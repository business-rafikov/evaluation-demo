"""Only listed hosts may be called."""

from collections.abc import Collection
from urllib.parse import urlsplit


class HostError(ValueError):
    """The address is not allowed."""


def check_url(url: str, allowed_hosts: Collection[str]) -> None:
    """Raise HostError unless the address is plain HTTP(S) to an allowed host."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
        _ = parts.port
    except ValueError:
        raise HostError("The address is not valid") from None
    if parts.scheme not in ("http", "https") or not host:
        raise HostError("The address must start with http:// or https://")
    if parts.username is not None or parts.password is not None:
        raise HostError("The address must not contain a user name or password")
    if host not in {name.lower() for name in allowed_hosts}:
        raise HostError(f"Host {host} is not in EVALUATOR_ALLOWED_HOSTS")
