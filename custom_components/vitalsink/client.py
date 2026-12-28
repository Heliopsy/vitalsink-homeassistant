"""Talks to the vitalsink server, and to nobody else."""

from __future__ import annotations

import ipaddress
import json
from dataclasses import dataclass, field
from typing import Any

import aiohttp
from yarl import URL

_TIMEOUT = aiohttp.ClientTimeout(total=60, connect=15)
_MAX_ANSWER = 64 * 1024


class InvalidAddressError(ValueError):
    """The text is not an address."""


class NotEncryptedError(ValueError):
    """Plain http outside this machine."""


class ClientError(Exception):
    """The server cannot be used. The name of the class is the reason."""


class UnreachableError(ClientError):
    """No answer."""


class CertificateError(ClientError):
    """The certificate is not trusted."""


class WrongCodeError(ClientError):
    """The pairing code is wrong, used or expired."""


class FormatOffError(ClientError):
    """The generic format is off, or this is not vitalsink."""


class UnexpectedAnswerError(ClientError):
    """Any other answer."""


def clean_address(text: str) -> str:
    """Return the origin of the server. People paste addresses of single pages."""
    text = text.strip()
    if "://" not in text:
        text = f"https://{text}"
    try:
        url = URL(text)
        port = url.port
    except ValueError as err:
        raise InvalidAddressError from err
    if url.scheme not in ("http", "https") or not url.host or port is None:
        raise InvalidAddressError
    if url.scheme == "http" and not _is_this_machine(url.host):
        raise NotEncryptedError
    return str(url.origin())


def _is_this_machine(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@dataclass(frozen=True)
class Answer:
    """What the server said to an upload."""

    status: int
    data: dict[str, Any] = field(default_factory=dict)
    retry_after: float | None = None


class Client:
    """One server and one token."""

    def __init__(self, session: aiohttp.ClientSession, address: str, token: str = "") -> None:
        """Take a session that checks certificates."""
        self._session = session
        self._address = address
        self._token = token

    async def pair(self, code: str) -> tuple[str, int]:
        """Exchange a pairing code for a token and the size limit of a message."""
        answer = await self._post("pair", json={"code": code})
        if answer.status == 200:
            token, max_bytes = answer.data.get("token"), answer.data.get("max_bytes")
            if isinstance(token, str) and token and isinstance(max_bytes, int) and max_bytes > 0:
                return token, max_bytes
            raise FormatOffError
        if answer.status in (401, 422):
            raise WrongCodeError
        if answer.status in (404, 405):
            raise FormatOffError
        raise UnexpectedAnswerError

    async def upload(self, body: bytes) -> Answer:
        """Send one message, compressed with gzip."""
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
            "Content-Encoding": "gzip",
        }
        return await self._post("upload", data=body, headers=headers)

    async def _post(self, what: str, **kwargs: Any) -> Answer:
        try:
            # A redirect would send the token to an address that nobody entered.
            async with self._session.post(
                f"{self._address}/v1/generic/{what}",
                allow_redirects=False,
                timeout=_TIMEOUT,
                **kwargs,
            ) as response:
                raw = await response.content.read(_MAX_ANSWER)
                try:
                    data = json.loads(raw)
                except ValueError:
                    data = {}
                if not isinstance(data, dict):
                    data = {}
                wait = response.headers.get("Retry-After", "")
                return Answer(response.status, data, float(wait) if wait.isdecimal() else None)
        except aiohttp.ClientConnectorCertificateError, aiohttp.ClientConnectorSSLError:
            raise CertificateError from None
        except aiohttp.ClientError, TimeoutError, OSError:
            # The original error is left out on purpose, it can contain the address.
            raise UnreachableError from None
