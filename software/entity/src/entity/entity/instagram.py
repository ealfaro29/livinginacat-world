"""Recognize explicit Instagram profile and New post navigation requests."""

import re
from dataclasses import dataclass

_COMPOSER_ES = re.compile(
    r"(?:por favor[, ]+)?"
    r"(?:(?:abr[ií]|abrime|abre|abra|abrir|inici[aá]|iniciar|empez[aá]|empieza|"
    r"cre[aá]|crear|haz|hac[ée]|hacer|quiero(?: abrir| iniciar| crear)?) )?"
    r"(?:(?:un|una|el|la) )?"
    r"(?:(?:pantalla de )?(?:nuevo post|nueva publicaci[oó]n)|creador de publicaciones)"
    r"(?: (?:en|de) instagram)?(?:,? por favor)?"
)
_COMPOSER_EN = re.compile(
    r"(?:please[, ]+)?(?:(?:open|start|create|make|i want(?: to open| to start)?) )?"
    r"(?:(?:a|the) )?(?:(?:instagram(?:'s|’s)? )?(?:new (?:feed )?post(?: screen)?|post composer)|"
    r"new instagram post)(?: (?:on|in|for) instagram)?(?:,? please)?"
)


def instagram_composer_language(instructions: str | None) -> str | None:
    """Only a complete blank-composer command requests leaving the picker open."""
    if not instructions:
        return None
    text = " ".join(instructions.casefold().split()).lstrip("¡").rstrip(".!")
    if _COMPOSER_ES.fullmatch(text):
        return "es"
    if _COMPOSER_EN.fullmatch(text):
        return "en"
    return None


@dataclass(frozen=True)
class InstagramProfileRequest:
    username: str
    continuation: str
    language: str


# Keep the handle ASCII even though the surrounding words are case-insensitive.
# Instagram handles may contain internal periods. A trailing sentence period is
# consumed separately, never becoming part of the profile sent to the phone.
_NAME = r"(?P<username>(?-i:[A-Za-z0-9_](?:[A-Za-z0-9_.]{0,28}[A-Za-z0-9_])?))"
# Without @ or the word "profile", a name such as Reels may refer to the UI.
_FEATURES = {
    "activity",
    "actividad",
    "ajustes",
    "archivo",
    "archive",
    "buscar",
    "chats",
    "configuracion",
    "direct",
    "dm",
    "dms",
    "explorar",
    "explore",
    "feed",
    "guardados",
    "historia",
    "historias",
    "home",
    "inbox",
    "inicio",
    "live",
    "mensajes",
    "messages",
    "notificaciones",
    "notifications",
    "perfil",
    "profile",
    "reel",
    "reels",
    "saved",
    "search",
    "settings",
    "stories",
    "story",
    "tienda",
}
# For a search verb an unqualified, unquoted word is a query. A leading @
# or an explicit account/profile noun identifies the requested account.
_FIND_ES = r"(?:busc[aá]|busque|buscar|encontr[áa]|encuentra)"
_FIND_EN = r"(?:search(?:\s+for)?|look\s+(?:up|for)|find)"
_ACCOUNT_ES = (
    r"(?:(?:a\s+)?@|(?:(?:el|al)\s+(?:perfil|usuario)|(?:a\s+)?la\s+cuenta|perfil|cuenta|usuario)"
    r"\s+(?:de\s+)?@?)"
)
_ACCOUNT_EN = r"(?:@|(?:the\s+)?(?:profile|account|user)\s+(?:(?:of|for)\s+)?@?)"
_FORMS = {
    "es": (
        rf"(?:abrí|abre|abra|abrir|visitá|visita|visitar)\s+(?P<profile>(?:el\s+)?perfil\s+de\s+)?(?P<at>@?){_NAME}\s+en\s+instagram",
        rf"(?:abrí|abre|abra|abrir|{_FIND_ES})\s+(?:el\s+)?perfil\s+de\s+instagram\s+de\s+@?{_NAME}",
        rf"{_FIND_ES}\s+{_ACCOUNT_ES}{_NAME}\s+en\s+instagram",
        rf"{_FIND_ES}\s+en\s+instagram\s+{_ACCOUNT_ES}{_NAME}",
    ),
    "en": (
        rf"(?:open|visit|go\s+to)\s+(?P<profile>(?:the\s+)?profile\s+(?:of|for)\s+)?(?P<at>@?){_NAME}\s+(?:on|in)\s+instagram",
        rf"(?:open|visit|go\s+to|{_FIND_EN})\s+(?:the\s+)?instagram\s+(?:profile|account)\s+(?:of|for)\s+@?{_NAME}",
        rf"{_FIND_EN}\s+{_ACCOUNT_EN}{_NAME}\s+(?:on|in)\s+instagram",
        rf"(?:search|look\s+up|find)\s+(?:(?:on|in)\s+)?instagram\s+for\s+{_ACCOUNT_EN}{_NAME}",
    ),
}
_JOINS = {
    "es": r"(?:y(?:\s+(?:luego|despu[ée]s))?|luego|despu[ée]s|pero)",
    "en": r"(?:and(?:\s+then)?|then|but)",
}
# A request for search results can explicitly rule out entering the account.
# A negated follow, like or other downstream action instead stays in the handoff.
_NO_PROFILE_VISIT = re.compile(
    r"\b(?:no\s+(?:(?:lo|la)\s+abr[aá]s?|(?:abr[aá]s?|entr[eé]s?|visit[eé]s?)\s+"
    r"(?:(?:al?|en)\s+)?(?:(?:el|la|su)\s+)?(?:perfil|cuenta))|"
    r"(?:(?:do\s+not|don['’]t|never)\s+(?:open|visit|enter|go\s+to)|without\s+(?:opening|visiting))"
    r"\s+(?:it|(?:(?:the|their|that|this|his|her)\s+)?(?:account|profile)))\b",
    re.IGNORECASE,
)
_PLEASE = {"es": r"(?:por\s+favor[, ]+)?", "en": r"(?:please[, ]+)?"}
_FOLLOW_CURRENT = {
    "es": (
        r"(?:s[íi]guel[oa]|segu[íi]l[oa]|seguirl[oa]|"
        r"(?:segu[íi]|sigue|siga|seguir)\s+(?:a\s+)?"
        r"(?:(?:la|esta)\s+(?:cuenta|p[áa]gina)|(?:el|este)\s+perfil)|"
        r"(?:dale|le\s+d[ée])\s+(?:a\s+)?(?:seguir|follow))"
    ),
    "en": (
        r"follow(?:\s+(?:them|him|her|it|(?:this|the)\s+(?:account|profile|page)))?"
    ),
}

_FOLLOW_DIRECT = {
    "es": (
        rf"(?:segu[íi]|sigue|siga|seguir)\s+(?:a\s+)?(?P<at>@?){_NAME}"
        r"(?P<platform>\s+en\s+instagram)?"
    ),
    "en": (rf"follow\s+(?P<at>@?){_NAME}(?P<platform>\s+(?:on|in)\s+instagram)?"),
}


def direct_instagram_follow(instructions: str) -> InstagramProfileRequest | None:
    """An explicit Instagram destination allows a username without an @ prefix."""
    for language, form in _FOLLOW_DIRECT.items():
        if match := re.fullmatch(
            _PLEASE[language] + form + r"[.!]?", instructions, re.I
        ):
            username = match["username"]
            if match["at"] or (
                match["platform"]
                and username.casefold() not in _FEATURES
                and username.casefold() not in {"me", "us"}
                and not follows_current_profile(instructions[: match.start("platform")])
            ):
                return InstagramProfileRequest(username, instructions, language)
    return None


_UNFOLLOW_ES = r"(?:dej[aá]|deje|dejar)\s+de\s+seguir"
_UNFOLLOW_CURRENT = {
    "en": r"unfollow(?:\s+(?:them|him|her|it|(?:this|the)\s+(?:account|profile|page)))?",
    "es": _UNFOLLOW_ES
    + r"(?:l[oa]|(?:\s+(?:a\s+)?(?:(?:la|esta)\s+(?:cuenta|p[áa]gina)|(?:el|este)\s+perfil))?)",
}
_UNFOLLOW_DIRECT = {
    "en": rf"unfollow\s+@{_NAME}(?:\s+(?:on|in)\s+instagram)?",
    "es": rf"{_UNFOLLOW_ES}\s+(?:a\s+)?@{_NAME}(?:\s+en\s+instagram)?",
}

_UNFOLLOW_HOME = (
    r"\s*,?\s+(?:(?:and(?: then)?|then)\s+(?:go|return)\s+(?:to\s+)?(?:the\s+)?home(?: screen)?"
    r"|(?:y(?: luego)?|luego)\s+(?:volv[ée]|vuelve|vuelva|regres[áa])\s+(?:a|al)\s+(?:inicio|home))"
)


def unfollows_current_profile(instructions: str, username: str) -> bool:
    """Match a complete affirmative instruction for this verified account only."""
    text = instructions.strip().rstrip(".!").strip()
    # Home is the task runner's normal close. Recognize that explicit final
    # clause without authorizing arbitrary conditions or another operation.
    text = re.sub(_UNFOLLOW_HOME + "$", "", text, flags=re.I)
    for lang, phrase in _UNFOLLOW_CURRENT.items():
        if re.fullmatch(_PLEASE[lang] + phrase, text, re.I):
            return True
        direct = re.fullmatch(_PLEASE[lang] + _UNFOLLOW_DIRECT[lang], text, re.I)
        if direct and direct["username"].casefold() == username.casefold():
            return True
    return False


def unfollow_language(instructions: str) -> str | None:
    """Fence off ambiguous Instagram relationship changes from generic execution."""
    clause = (
        r"(?:^|[,.;!?¿¡]|\b(?:and(?: then)?|then|but|y(?: luego)?|luego|pero|despu[ée]s)\b)"
        r"\s*(?:(?:please|por favor)\s+)?"
    )
    if re.search(
        clause + r"(?:(?:do not|don['’]t|never)\s+)?unfollow\b", instructions, re.I
    ):
        return "en"
    if re.search(
        clause + r"(?:no\s+)?dej\w*\s+de\s+seguir(?:l[oa])?\b", instructions, re.I
    ):
        return "es"
    return None


def unsupported_instagram_unfollow(
    instructions: str, profile: InstagramProfileRequest | None
) -> str | None:
    language = unfollow_language(instructions)
    if not language:
        return None
    if profile is not None:
        return (
            None
            if unfollows_current_profile(profile.continuation, profile.username)
            else profile.language
        )
    if re.search(r"\binstagram\b", instructions, re.I):
        return language
    if "@" in instructions and not re.search(
        r"\b(?:on|in|en)\s+(?:facebook|youtube|twitter|tiktok|threads|bluesky|x)\b",
        instructions,
        re.I,
    ):
        return language
    return None


def follows_current_profile(command: str) -> bool:
    """Recognize only an affirmative follow on the profile already opened."""
    return any(
        re.fullmatch(_PLEASE[lang] + action, command, re.IGNORECASE)
        for lang, action in _FOLLOW_CURRENT.items()
    )


_OPEN = [
    (
        lang,
        re.compile(
            _PLEASE[lang]
            + form
            + rf"(?:(?:\s*,\s*|\s+){_JOINS[lang]}\s+(?P<rest>\S[\s\S]*))?[.!]?",
            re.IGNORECASE,
        ),
    )
    for lang, forms in _FORMS.items()
    for form in forms
]
# In shorthand requests, the @handle and an explicit follow identify the
# Instagram workflow. Match the whole instruction to exclude other platforms,
# conditions and targets.
_OPEN.extend(
    (
        lang,
        re.compile(
            _PLEASE[lang]
            + verb
            + rf"\s+@{_NAME}(?:\s*,\s*|\s+){_JOINS[lang]}\s+"
            + rf"(?P<rest>{_PLEASE[lang]}(?:{_FOLLOW_CURRENT[lang]}|{_UNFOLLOW_CURRENT[lang]}))[.!]?",
            re.IGNORECASE,
        ),
    )
    for lang, verb in (
        ("es", rf"(?:abr[íi]|abre|abra|abrir|visit[áa]|visitar|{_FIND_ES})"),
        ("en", rf"(?:open|visit|go\s+to|{_FIND_EN})"),
    )
)
_PROFILE_ACTIONS = [
    (
        "es",
        re.compile(
            _PLEASE["es"]
            + r"(?:(?:dale|da|dá)\s+(?:like|me\s+gusta)|like)\s+"
            + r"(?:(?:al\s+post|a\s+la\s+publicaci[oó]n)\s+m[áa]s\s+(?:nuev[oa]|reciente)|"
            + r"al\s+[uú]ltimo\s+post|a\s+la\s+[uú]ltima\s+publicaci[oó]n)"
            + rf"\s+de\s+(?P<at>@?){_NAME}(?P<platform>\s+en\s+instagram)?[.!]?",
            re.IGNORECASE,
        ),
    ),
    (
        "en",
        re.compile(
            _PLEASE["en"]
            + r"like\s+(?:the\s+)?(?:latest|newest|most\s+recent)\s+post\s+(?:from|by)\s+"
            + rf"(?P<at>@?){_NAME}(?P<platform>\s+on\s+instagram)?[.!]?",
            re.IGNORECASE,
        ),
    ),
]
_PROFILE_ACTIONS.extend(
    (lang, re.compile(_PLEASE[lang] + phrase + rf"(?:{_UNFOLLOW_HOME})?[.!]?", re.I))
    for lang, phrase in _UNFOLLOW_DIRECT.items()
)


def forbids_profile_visit(instructions: str) -> bool:
    return _NO_PROFILE_VISIT.search(instructions) is not None


def instagram_profile_request(
    instructions: str | None,
) -> InstagramProfileRequest | None:
    if not instructions:
        return None
    text = instructions.strip()
    if text.count("@") > 1 or text.endswith("?"):
        return None
    for language, pattern in _OPEN:
        if match := pattern.fullmatch(text):
            username = match["username"]
            rest = match["rest"] or ""
            fields = match.groupdict()
            if (
                "at" in fields
                and not fields["at"]
                and not fields["profile"]
                and username.lower() in _FEATURES
            ):
                return None
            if (
                "@" in rest
                or rest.startswith("#")
                or re.fullmatch(
                    r"(?:(?:en|on|in)\s+)?(?:instagram|youtube|twitter|x)[.!]?",
                    rest,
                    re.I,
                )
                or forbids_profile_visit(rest)
            ):
                return None
            return InstagramProfileRequest(username, rest, language)
    if follow := direct_instagram_follow(text):
        return follow
    for language, pattern in _PROFILE_ACTIONS:
        if match := pattern.fullmatch(text):
            fields = match.groupdict()
            if "platform" in fields and not (fields["at"] or fields["platform"]):
                continue
            return InstagramProfileRequest(match["username"], text, language)
    return None
