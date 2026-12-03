import pytest

from entity.entity.social_search import social_search_request
from entity.entity.tasks import Tasks


@pytest.mark.parametrize(
    ("text", "kind", "query", "rest"),
    [
        (
            "Buscá en YouTube ciencia y tecnología",
            "youtube_search",
            "ciencia y tecnología",
            "",
        ),
        ("search X for C++ & R&D #42", "x_search", "C++ & R&D #42", ""),
        (
            "busca «robots en X y YouTube» en Instagram y abre el primer resultado",
            "instagram_search",
            "robots en X y YouTube",
            "abre el primer resultado",
        ),
        (
            'Look up "cats on X and other places" on YouTube',
            "youtube_search",
            "cats on X and other places",
            "",
        ),
        (
            "Por favor, buscá en X «rock y después pop»",
            "x_search",
            "rock y después pop",
            "",
        ),
        (
            'Search YouTube for songs "and then we danced" today, then open the first result',
            "youtube_search",
            'songs "and then we danced" today',
            "open the first result",
        ),
        (
            "Buscá en X temas “rock y después pop” y luego describí el primero",
            "x_search",
            "temas “rock y después pop”",
            "describí el primero",
        ),
        (
            "Buscá en Instagram canciones «ahora y después»",
            "instagram_search",
            "canciones «ahora y después»",
            "",
        ),
        (
            "Search YouTube for songs 'don't stop, then slow down' today, then open it",
            "youtube_search",
            "songs 'don't stop, then slow down' today",
            "open it",
        ),
        (
            "Search X for don't stop, then read the first title",
            "x_search",
            "don't stop",
            "read the first title",
        ),
        (
            'Search X for songs "slow, then open mail',
            "x_search",
            'songs "slow, then open mail',
            "",
        ),
        (
            "Search X for songs ‘don’t stop and then leave’ today",
            "x_search",
            "songs ‘don’t stop and then leave’ today",
            "",
        ),
        ("search for X on YouTube", "youtube_search", "X", ""),
        ("search YouTube for What I copied", "youtube_search", None, ""),
        ("buscá lo que copié en Instagram", "instagram_search", None, ""),
        ("busca el contenido del portapapeles en X", "x_search", None, ""),
        (
            "search for the contents of my clipboard on Twitter, then read the first result",
            "x_search",
            None,
            "read the first result",
        ),
        ("buscá en X «mi portapapeles»", "x_search", "mi portapapeles", ""),
        ("buscá en YouTube 🐈‍⬛ #café +  IA", "youtube_search", "🐈‍⬛ #café +  IA", ""),
    ],
)
def test_search_routes_preserve_the_query_or_select_local_clipboard(
    text, kind, query, rest
):
    result = social_search_request(text)
    assert result is not None
    assert (result.kind, result.query, result.continuation) == (kind, query, rest)


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "no busques gatos en X",
        "cómo buscar gatos en YouTube",
        "search for perros",
        "busca Instagram",
        "busca en YouTube",
        "busca en X y YouTube",
        "search for cats on X and YouTube",
        "busca en YouTube robots solo si tengo wifi",
        "busca en YouTube a\nb",
        "busca en X a\x00b",
        "busca en X a\x80b",
        "search X for " + "猫" * 201,
    ],
)
def test_ambiguous_or_invalid_search_keeps_general_runner(text):
    assert social_search_request(text) is None


def test_paired_phone_sees_only_one_search_argument_while_task_is_active(tmp_path):
    tasks = Tasks(tmp_path / "queue.sqlite")
    first = tasks.submit(
        "busca gatos en YouTube y describe la miniatura", "search-text"
    )
    second = tasks.submit("buscá en X lo que copié", "search-clipboard")
    assert tasks.phone_action() is None
    assert tasks.claim_due()["id"] == first
    assert tasks.phone_action() == {
        "id": first,
        "kind": "youtube_search",
        "query": "gatos",
    }
    tasks.control(first, "pause")
    assert tasks.phone_action() is None
    tasks.control(first, "resume")
    tasks.control(first, "stop")
    assert tasks.phone_action() is None
    # A new process reads an already-queued request from durable storage.
    tasks = Tasks(tmp_path / "queue.sqlite")
    tasks.recover()
    assert tasks.claim_due()["id"] == second
    assert tasks.phone_action() == {
        "id": second,
        "kind": "x_search",
        "source": "clipboard",
    }
