"""Route an explicit one-platform search while preserving the operator's query."""

import re
from dataclasses import dataclass

from entity.entity.instagram import forbids_profile_visit, instagram_profile_request


@dataclass(frozen=True)
class SocialSearchRequest:
    kind: str
    query: str | None  # None explicitly selects the current iPhone clipboard.
    language: str
    continuation: str = ""


_SERVICE = r"(?P<service>instagram|youtube|twitter|x)"
_PREFIX = re.compile(
    r"^(?:(?:por favor[, ]+)?(?P<es>busc[aá]|buscar|busque|encontr[áa]|encuentra)|"
    r"(?:please[, ]+)?(?P<en>search|look up|look for|find))\s+",
    re.I,
)
_SERVICE_FIRST = {
    "es": re.compile(rf"en\s+{_SERVICE}(?:\s*:\s*|\s+)(?P<terms>.+)", re.I),
    "en": re.compile(
        rf"(?:(?:on|in)\s+)?{_SERVICE}(?:\s+for\s+|\s*:\s*)(?P<terms>.+)", re.I
    ),
}
_JOIN = (
    r"(?:\s*,\s*|\s+)(?:y(?:\s+(?:luego|después))?|and(?:\s+then)?|then|"
    r"(?:pero|but)(?=\s+(?:no|do not|don['’]t|never)\b))\s+"
)
# Treat quoted phrases as units when locating the destination. "On X and ..."
# inside a query must never select the wrong service.
_PHRASES = r'(?:"[^"]*"|“[^”]*”|«[^»]*»|[^"“«])+?'
_SERVICE_LAST = {
    lang: re.compile(
        rf"{lead}(?P<terms>{_PHRASES})\s+{prep}\s+{_SERVICE}(?:{_JOIN}(?P<rest>.+)|[.!]?)",
        re.I,
    )
    for lang, lead, prep in (("es", "", "en"), ("en", r"(?:for\s+)?", "(?:on|in)"))
}
_QUOTES = {'"': '"', "“": "”", "«": "»", "'": "'"}
# Apostrophes inside words are literal. An open quote protects the remainder
# from becoming an unintended second instruction.
_QUOTED_SPAN = re.compile(
    r'"[^"]*(?:"|$)|“[^”]*(?:”|$)|«[^»]*(?:»|$)'
    r"|‘(?:[^’]|’(?=\w))*(?:’|$)|(?<!\w)'(?:[^']|'(?=\w))*(?:'|$)"
)
_NEXT = re.compile(_JOIN + r"(?P<rest>.+)", re.I)
_HANDLE_THEN = re.compile(r"(?P<handle>@[A-Za-z0-9_.]{1,30})" + _NEXT.pattern, re.I)
_SEQUENCE = re.compile(
    r"(?:,?\s+(?:and then|y (?:luego|después)|then)\s+|,\s*(?:then|luego|después)\s+)",
    re.I,
)
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_CONDITIONAL = re.compile(r"\s+(?:only if|unless|solo si|sólo si|a menos que)\s+", re.I)
_KINDS = {
    "instagram": "instagram_search",
    "youtube": "youtube_search",
    "x": "x_search",
    "twitter": "x_search",
}
_ANOTHER_SERVICE = re.compile(
    r"(?:y\s+|and\s+)?(?:en\s+|on\s+)?(?:instagram|youtube|twitter|x)(?:\s+for\b.*)?[.!]?",
    re.I,
)
_CLIPBOARD = re.compile(
    r"(?:lo que (?:copié|copie|acabo de copiar|está en (?:mi|el) (?:portapapeles|clipboard))|"
    r"(?:(?:el )?(?:texto|contenido) (?:del|de mi) )?(?:(?:el|mi) )?(?:portapapeles|clipboard)|"
    r"(?:what I (?:just )?copied|(?:(?:the )?(?:contents|text) (?:of|on|in) )?(?:my |the )?clipboard(?: contents)?))"
    r"(?: del iPhone| on (?:my|the) iPhone)?[.!]?",
    re.I,
)


def _terms_and_rest(terms: str, rest: str) -> tuple[str, str, bool] | None:
    terms = terms.strip()
    if not terms:
        return None
    # A quoted search may itself contain a platform, punctuation, or a conjunction.
    if end := _QUOTES.get(terms[0]):
        close = terms.find(end, 1)
        if close == len(terms) - 1:
            return terms[1:close].strip(), rest, True
        if close > 0 and not rest and (join := _NEXT.fullmatch(terms[close + 1 :])):
            return terms[1:close].strip(), join["rest"], True
        if close > 0 and not rest and terms[close + 1 :] in (".", "!"):
            return terms[1:close].strip(), "", True
    # Keep indices aligned with the original so the exact search text and
    # continuation survive masking, including punctuation and inner spaces.
    outside = _QUOTED_SPAN.sub(lambda span: "\x00" * len(span[0]), terms)
    if _CONDITIONAL.search(outside):
        return None
    if not rest and (join := _SEQUENCE.search(outside)):
        return terms[: join.start()].strip(), terms[join.end() :].strip(), False
    return terms, rest, False


def social_search_request(instructions: str | None) -> SocialSearchRequest | None:
    if not instructions or _CONTROL.search(instructions):
        return None
    text = instructions.strip()
    verb = _PREFIX.match(text)
    if not verb:
        return None
    language = "es" if verb["es"] else "en"
    body = text[verb.end() :]
    first = _SERVICE_FIRST[language].fullmatch(body)
    match = first or _SERVICE_LAST[language].fullmatch(body)
    if not match:
        return None
    terms, rest = match["terms"], "" if first else (match["rest"] or "")
    if match["service"].casefold() == "instagram":
        if instagram_profile_request(text):
            # The paired phone and dispatcher must both choose the profile shortcut.
            return None
        if (
            first
            and (handle := _HANDLE_THEN.fullmatch(terms))
            and forbids_profile_visit(handle["rest"])
        ):
            terms, rest = handle["handle"], handle["rest"]
    split = _terms_and_rest(terms, rest)
    if split is None:
        return None
    terms, rest, quoted = split
    if not 1 <= len(terms) <= 200 or _ANOTHER_SERVICE.fullmatch(rest):
        return None
    if (
        first
        and not quoted
        and re.match(r"(?:y|and)\s+(?:instagram|youtube|twitter|x)\b", terms, re.I)
    ):
        return None
    use_clipboard = not quoted and _CLIPBOARD.fullmatch(terms)
    return SocialSearchRequest(
        _KINDS[match["service"].lower()],
        None if use_clipboard else terms,
        language,
        rest,
    )
