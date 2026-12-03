"""Recognize operator requests that consist entirely of opening one web address."""

import re
from urllib.parse import urlsplit


_OPEN = r"(?:open|visit|navigate\s+to|go\s+to|abrir|abrí|abre|abra|visitá|visita|visitar|andá\s+a|ir\s+a|ve\s+a|naveg(?:á|a|ar)\s+a)"
_REQUEST = re.compile(
    rf"(?:(?:please\s+|por\s+favor[, ]+)?(?:open\s+safari\s+and\s+|(?:abrir|abrí|abre|abra)\s+safari\s+y\s+)?"
    rf"{_OPEN}\s+(?:(?:the\s+(?:url|page)|la\s+(?:url|página))\s+)?"
    r"(?:(?:in|en)\s+safari\s+)?)(?P<url>[^\s<>\"\\]+)"
    r"(?:\s+(?:in|en)\s+safari)?",
    re.IGNORECASE,
)


def safari_url(instructions: str | None) -> str | None:
    if not instructions or not (match := _REQUEST.fullmatch(instructions.strip())):
        return None
    url = match["url"]
    if any(ord(char) < 32 or ord(char) == 127 for char in url):
        return None
    bare = not url.lower().startswith(("http://", "https://"))
    if bare:
        url = "https://" + url.removeprefix("//")
    try:
        address = urlsplit(url)
        if (
            not address.hostname
            or address.username is not None
            or (bare and address.netloc.endswith(":"))
        ):
            return None
        if bare and ":" not in address.hostname and address.hostname != "localhost":
            # Only infer a scheme for recognizable web hosts. Don't turn an
            # app name or an alternate scheme into a web-navigation task.
            host = address.hostname.encode("idna").decode("ascii")
            if not re.fullmatch(
                r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]*[a-z0-9])?",
                host,
            ):
                return None
        # Reading the port also rejects out-of-range or malformed port numbers.
        _ = address.port
    except ValueError:
        return None
    return url
