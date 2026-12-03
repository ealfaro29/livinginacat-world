import pytest

from entity.entity.instagram import InstagramProfileRequest, instagram_profile_request
from entity.entity.social_search import social_search_request
from entity.entity.tasks import Tasks


@pytest.mark.parametrize(
    ("text", "username", "continuation", "lang"),
    [
        (
            "abre @chatgptricks en instagram y dale like al post mas nuevo",
            "chatgptricks",
            "dale like al post mas nuevo",
            "es",
        ),
        ("abre chatgptricks en instagram", "chatgptricks", "", "es"),
        ("Abrí el perfil de Reels en Instagram", "Reels", "", "es"),
        ("Open @reels on Instagram", "reels", "", "en"),
        ("open A.b_2 on Instagram and read the bio", "A.b_2", "read the bio", "en"),
        (
            "Follow evolving.ai on instagram",
            "evolving.ai",
            "Follow evolving.ai on instagram",
            "en",
        ),
        (
            "Follow @evolving.ai in Instagram",
            "evolving.ai",
            "Follow @evolving.ai in Instagram",
            "en",
        ),
        (
            "Sigue a evolving.ai en Instagram",
            "evolving.ai",
            "Sigue a evolving.ai en Instagram",
            "es",
        ),
        (
            "Abrí chatgptricks en Instagram y dale like al post más nuevo",
            "chatgptricks",
            "dale like al post más nuevo",
            "es",
        ),
        (
            "like the newest post from foo on Instagram",
            "foo",
            "like the newest post from foo on Instagram",
            "en",
        ),
        ("Por favor, abrí el perfil de Instagram de @Cato.1_", "Cato.1_", "", "es"),
        (
            "Visit @one_two on Instagram, then describe the bio.",
            "one_two",
            "describe the bio.",
            "en",
        ),
        ("Open the Instagram profile for a.b.", "a.b", "", "en"),
        (
            "Visit @a on Instagram and do not like anything",
            "a",
            "do not like anything",
            "en",
        ),
        (
            "like the newest post from @foo on Instagram",
            "foo",
            "like the newest post from @foo on Instagram",
            "en",
        ),
    ],
)
def test_explicit_profile(text, username, continuation, lang):
    assert instagram_profile_request(text) == InstagramProfileRequest(
        username, continuation, lang
    )


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "no abras @gato en Instagram",
        "¿abre @gato en Instagram?",
        "Publicá una foto con la mención @gato en Instagram",
        "If I say 'open @gato on Instagram', what happens?",
        "open @gato on Instagram if it is Friday",
        "open @a/b on instagram",
        "open @a?b on instagram",
        "open @a%2Fb on instagram",
        "open @a\nb on instagram",
        "open @ɡato on instagram",
        "open @ſnake on instagram",
        "open @" + "a" * 31 + " on instagram",
        "open @one on Instagram and follow @two",
        "go to @someone on X and follow the page",
        "go to @someone and follow the page on YouTube",
        "go to someone and follow the page",
        "go to @someone and follow the page if it is public",
        "go to @someone and don't follow the page",
        "go to @one and follow @two",
        "Abrí @gato y no le des seguir",
        "Buscá @gato y seguí la página en X",
        "like al ultimo post de @gato en X",
        "no le des like al ultimo post de @gato",
        "like al ultimo post de gato",
        "like the latest post by @gato on Facebook",
        "dale like al último post de @uno y @dos",
        "open one on Instagram and follow @two",
        "Follow evolving.ai on Threads",
        "Follow evolving.ai",
        "Follow evolving.ai and other.ai on Instagram",
        "Follow evolving.ai on Instagram if it is public",
        "Follow them on Instagram",
        "Follow me on Instagram",
        "Follow feed on Instagram",
        "open Settings on Instagram",
        "abre mensajes en Instagram",
        "open Reels on Instagram",
        "open clean/room on Instagram",
        "abre la galería en Instagram",
        "abre " + "a" * 31 + " en Instagram",
    ],
)
def test_other_requests_keep_the_general_workflow(text):
    assert instagram_profile_request(text) is None


@pytest.mark.parametrize(
    ("instruction", "username", "continuation", "language"),
    [
        ("Busca @tbnalfaro en instagram y siguelo", "tbnalfaro", "siguelo", "es"),
        (
            "Buscá en Instagram @A_b.2 y seguí la cuenta",
            "A_b.2",
            "seguí la cuenta",
            "es",
        ),
        (
            "Busque la cuenta de gato en Instagram pero no la siga",
            "gato",
            "no la siga",
            "es",
        ),
        ("Por favor, buscá a @gato en Instagram", "gato", "", "es"),
        (
            "Look up @tbnalfaro on Instagram and follow them",
            "tbnalfaro",
            "follow them",
            "en",
        ),
        (
            "Search Instagram for @tbnalfaro but don't follow them",
            "tbnalfaro",
            "don't follow them",
            "en",
        ),
        ("Please find the account for A.b_2 on Instagram", "A.b_2", "", "en"),
        ("Seguí a @gato en Instagram", "gato", "Seguí a @gato en Instagram", "es"),
        ("Follow @gato on Instagram", "gato", "Follow @gato on Instagram", "en"),
        (
            "go to @artificialntellligence and follow the page",
            "artificialntellligence",
            "follow the page",
            "en",
        ),
        ("Open @A.b_2 and follow this page!", "A.b_2", "follow this page", "en"),
        (
            "Abra @artificialmente y le dé seguir",
            "artificialmente",
            "le dé seguir",
            "es",
        ),
        ("Abrí @A.b_2 y seguí esta página", "A.b_2", "seguí esta página", "es"),
        ("Seguí a @gato", "gato", "Seguí a @gato", "es"),
        (
            "Dale like al ultimo post de @numiapilates",
            "numiapilates",
            "Dale like al ultimo post de @numiapilates",
            "es",
        ),
        (
            "like al ultimo post de @ivanelgrande",
            "ivanelgrande",
            "like al ultimo post de @ivanelgrande",
            "es",
        ),
        (
            "Dale me gusta a la última publicación de @Gato.2",
            "Gato.2",
            "Dale me gusta a la última publicación de @Gato.2",
            "es",
        ),
        (
            "Like the latest post by @Gato.2",
            "Gato.2",
            "Like the latest post by @Gato.2",
            "en",
        ),
    ],
)
def test_account_command_routes_exclusively_to_profilegram(
    instruction, username, continuation, language
):
    assert instagram_profile_request(instruction) == InstagramProfileRequest(
        username, continuation, language
    )
    assert social_search_request(instruction) is None


@pytest.mark.parametrize(
    ("instruction", "query"),
    [
        ("Busca #gatos en Instagram", "#gatos"),
        ("Buscá en Instagram gatos y perros", "gatos y perros"),
        (
            "Busca publicaciones que mencionan @gato en Instagram",
            "publicaciones que mencionan @gato",
        ),
        ("Search for posts mentioning @gato on Instagram", "posts mentioning @gato"),
        ('Search Instagram for "@gato"', "@gato"),
        ("Busca «@gato» en Instagram", "@gato"),
        ("Search cats on Instagram", "cats"),
        ("Busca en Instagram @gato y #robótica", "@gato y #robótica"),
        ("Buscá lo que copié en Instagram", None),
    ],
)
def test_instagram_topic_and_literal_searches_stay_on_searchgram(instruction, query):
    assert instagram_profile_request(instruction) is None
    search = social_search_request(instruction)
    assert (
        search is not None
        and search.kind == "instagram_search"
        and search.query == query
    )


@pytest.mark.parametrize(
    "instruction",
    [
        "No busques @tbnalfaro en Instagram",
        "No sigas a @tbnalfaro en Instagram",
        "Don't look up @tbnalfaro on Instagram",
        "Do not follow @tbnalfaro on Instagram",
        "Search for @tbnalfaro on Instagram and YouTube",
    ],
)
def test_negated_navigation_does_not_launch_either_shortcut(instruction):
    assert instagram_profile_request(instruction) is None
    assert social_search_request(instruction) is None


@pytest.mark.parametrize(
    ("instruction", "continuation"),
    [
        ("Busca @tbnalfaro en Instagram pero no abras su perfil", "no abras su perfil"),
        ("Busca en Instagram @gato y no entres a su perfil", "no entres a su perfil"),
        (
            "Search Instagram for @gato but don't open their profile",
            "don't open their profile",
        ),
        (
            "Find @gato on Instagram but do not visit their account",
            "do not visit their account",
        ),
    ],
)
def test_search_results_only_never_opens_the_account(instruction, continuation):
    assert instagram_profile_request(instruction) is None
    request = social_search_request(instruction)
    assert request is not None
    assert request.query in {"@tbnalfaro", "@gato"}
    assert request.continuation == continuation


def test_running_account_search_supplies_plain_handle_to_clipboard(tmp_path):
    tasks = Tasks(tmp_path / "queue.sqlite")
    task = tasks.submit("Busca @tbnalfaro en instagram y siguelo", "follow-profile")
    assert tasks.claim_due()["id"] == task
    assert tasks.phone_action() == {
        "id": task,
        "kind": "instagram_profile",
        "username": "tbnalfaro",
    }
    assert tasks.shortcut_clipboard_term(task) == "tbnalfaro"


def test_gallery_only_receives_handle_from_active_task(tmp_path):
    tasks = Tasks(tmp_path / "queue.sqlite")
    task = tasks.submit(
        "abre chatgptricks en instagram y lee el primer post", "test-ig-profile"
    )
    tasks.submit("open @other on instagram", "test-ig-other")
    assert tasks.phone_action() is None
    assert tasks.claim_due()["id"] == task
    prepared = {"id": task, "kind": "instagram_profile", "username": "chatgptricks"}
    assert tasks.phone_action() == prepared
    tasks.control(task, "pause")
    assert tasks.phone_action() is None
    tasks.control(task, "resume")
    assert tasks.phone_action() == prepared
    tasks.control(task, "stop")
    assert tasks.phone_action() is None
