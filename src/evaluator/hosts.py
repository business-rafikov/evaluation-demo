"""Checks an address before the service calls it.

The host must be on the list of allowed hosts. Hosts on the internet
must use https://, so that nobody can read the data on the way.
"""

from collections.abc import Collection
from ipaddress import ip_address
from urllib.parse import urlsplit


class HostError(ValueError):
    """The address is not allowed."""


def check_url(url: str, allowed_hosts: Collection[str]) -> None:
    """Raise HostError if the address or its host is not allowed."""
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
    if parts.scheme == "http" and not _is_local(host):
        raise HostError(f"Host {host} is on the internet, so its address must start with https://")


def _is_local(host: str) -> bool:
    """Tell if the host is on this computer or in a private network."""
    try:
        return ip_address(host).is_private
    except ValueError:
        pass
    if host.endswith((".internal", ".localhost")):
        return True
    # Names of Docker services have no dot. A number without dots is
    # another way to write an IP address.
    return "." not in host and not host.isdecimal() and not host.startswith("0x")
