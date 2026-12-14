"""Searching the photos in your own words (studio/search.py and step 2, studio/steps/pick_photos.py).

The fake image model (conftest.py) knows a few words: "lion", "zebra", "people", "animals"… A
search for "zebra" points the same way as the photos that show a zebra.
"""
import numpy as np
import pytest

from conftest import AXES, DIM, set_groups
from studio import search
from test_pick_photos import HERD, LIONS, PEOPLE_GROUP, VIEW_GROUP, settings


@pytest.fixture
def setup(new_project, steps):
    """The trip of test_pick_photos.py: lions (0-2), people (3-4), a view (5) and a herd of
    wildebeest (6-17) with zebras in photos 10 and 11."""
    from test_pick_photos import trip
    project = new_project(trip())
    grouping, picking, _ = steps
    set_groups(project, grouping, [LIONS, PEOPLE_GROUP, VIEW_GROUP, HERD])
    return project, grouping, picking


def keys(picking, project, **changes):
    return [c["key"] for c, _ in picking.listing(project, settings(**changes))["listed"]]


# ---------- The words ----------

def test_the_words_are_tidied():
    assert search.clean("  baby   animals ") == "baby animals"
    assert len(search.clean("x" * 100)) == search.MAX_LENGTH
    assert search.clean(None) == ""


def test_the_words_become_a_photo_caption():
    assert search.prompt("sunset") == "a photo of sunset"
    assert search.prompt("A photo of us at dinner") == "A photo of us at dinner"


def test_words_that_are_not_english_are_noticed():
    assert search.is_english("people in a car")
    assert not search.is_english("שקיעה")  # Hebrew: the image model learned English


def test_recent_searches_newest_first_each_once():
    assert search.remember(["zebra", "sunset"], "Sunset") == ["Sunset", "zebra"]
    assert search.remember([str(n) for n in range(10)], "new") == ["new", "0", "1", "2", "3", "4"]


# ---------- Which photos match ----------

def test_photos_close_to_the_best_match_match():
    similarity = np.array([0.30, 0.28, 0.26, 0.10])
    assert search.matches(similarity, [0, 1, 2, 3]) == [0, 1]             # within 0.03 of the best
    assert search.matches(similarity, [0, 1, 2, 3], wide=True) == [0, 1, 2]  # "Show more": within 0.06
    assert search.matches(similarity, [2, 3]) == [2]  # the best of the photos searched counts
    assert search.matches(similarity, []) == []


def test_the_best_match_comes_first():
    assert search.matches(np.array([0.10, 0.30, 0.29, 0.295]), [0, 1, 2, 3]) == [1, 3, 2]


# ---------- Searching in step 2 ----------

def test_a_search_lists_the_groups_with_matching_photos(setup):
    project, _, picking = setup
    assert keys(picking, project, q="lion") == [0]
    assert keys(picking, project, q="people") == [3]
    assert keys(picking, project, q="animals") == [0, 6]


def test_a_group_is_found_by_some_of_its_photos(setup):
    project, _, picking = setup
    info = picking.listing(project, settings(q="zebra"))
    [(card, focus)] = info["listed"]
    assert card["key"] == 6 and sorted(card["found"]) == [10, 11]   # the herd, by its 2 zebra photos
    view = picking.card_view(project, card, focus, settings(q="zebra"))
    assert view["cover"] in (10, 11) and view["count_text"] == "2 of 12 photos match"


def test_groups_are_listed_best_match_first(new_project, steps):
    def lion(strength):  # a photo that shows a lion more or less clearly
        v = np.zeros(DIM)
        v[AXES["lion"]], v[AXES["animals"]] = strength, 1 - strength
        return {"emb": v / np.linalg.norm(v)}
    project = new_project([lion(0.85), lion(0.95), lion(0.9)])
    grouping, picking, _ = steps
    set_groups(project, grouping, [[0], [1], [2]])
    s = picking.settings({"q": "lion"})
    assert s["order"] == "match"
    assert [c["key"] for c, _ in picking.listing(project, s)["listed"]] == [1, 2, 0]


def test_the_subject_chips_count_the_results(setup):
    project, _, picking = setup
    _, data = picking.main_page(project, {"q": "animals"})
    assert [(ch["key"], ch["groups"]) for ch in data["categories"]] == [("animals", 2)]
    assert data["all_groups"] == 2 and data["missing"] == []  # "not in the album yet" is about all photos


def test_a_search_within_a_subject_or_the_picked_photos(setup):
    project, _, picking = setup
    assert keys(picking, project, q="animals", subject="wildebeest") == [6]
    assert keys(picking, project, q="people", show="picked") == []
    picking.action(project, "pick", {"photo": 4, "on": True})
    assert keys(picking, project, q="people", show="picked") == [3]


def test_hidden_photos_are_not_found(setup):
    project, _, picking = setup
    picking.action(project, "hide", {"photos": [3, 4], "on": True})
    assert 3 not in keys(picking, project, q="people")  # (nothing else fits: the closest are shown)
    assert keys(picking, project, q="people", show="hidden") == [3]  # but found among the hidden ones


def test_an_opened_group_shows_its_matching_photos_first(setup):
    project, _, picking = setup
    _, data = picking.group_page(project, 6, {"q": "zebra"})
    assert sorted(p["id"] for p in data["photos"]) == [10, 11] and data["query"] == "zebra"
    assert "q=zebra" in data["all_link"] and "all=1" in data["all_link"]
    _, data = picking.group_page(project, 6, {"q": "zebra", "all": "1"})
    assert len(data["photos"]) == 12 and data["query"] == ""


def test_searches_are_remembered(setup):
    project, _, picking = setup
    picking.main_page(project, {"q": "zebra"})
    _, data = picking.main_page(project, {"q": "lion"})
    assert project.step_state("pick")["searches"] == ["lion", "zebra"]
    assert [words for words, _ in data["recent"]] == ["zebra"]  # not the one on the page


def test_the_order_and_the_address_follow_the_search(setup):
    _, _, picking = setup
    assert picking.settings({})["order"] == "time"
    assert picking.settings({"q": " lion "})["order"] == "match" and picking.settings({"q": " lion "})["q"] == "lion"
    assert picking.settings({"q": "lion", "order": "time"})["order"] == "time"
    assert picking.settings({"order": "match"})["order"] == "time"   # no best match without a search
    assert picking.settings({"more": "1"})["more"] == ""
    assert picking.address(**picking.settings({"q": "lion"})) == "/step/pick?q=lion"
    assert picking.address(**picking.settings({"q": "lion", "order": "time"})) == "/step/pick?order=time&q=lion"


def test_words_that_are_not_english_get_a_note(setup):
    project, _, picking = setup
    _, data = picking.main_page(project, {"q": "שקיעה"})
    assert data["english"] is False
    assert "searches" not in project.step_state("pick")  # not kept as a recent search: it finds nothing


# ---------- New words: the image model embeds them first ----------

@pytest.fixture
def new_words(monkeypatch):
    """Search words the image model has not seen yet; records what it embeds."""
    embedded = []
    monkeypatch.setattr(search, "needs_model", lambda query: query not in embedded)
    monkeypatch.setattr(search, "embed", embedded.append)
    return embedded


def test_new_words_are_embedded_at_once_when_the_model_is_loaded(setup, new_words, monkeypatch):
    project, _, picking = setup
    monkeypatch.setattr(search, "model_loaded", lambda: True)
    assert picking.prepare(project, {"q": "sunset"}) is None and new_words == ["sunset"]
    assert picking.prepare(project, {"q": "sunset"}) is None and new_words == ["sunset"]  # once


def test_the_first_search_waits_for_the_model(setup, new_words, monkeypatch):
    project, _, picking = setup
    monkeypatch.setattr(search, "model_loaded", lambda: False)
    job = picking.prepare(project, {"q": "sunset"})
    assert job is not None and "sunset" in job.title  # the progress page is shown meanwhile
    job.thread.join(5)
    assert job.finished and job.error is None and new_words == ["sunset"]
    assert picking.prepare(project, {"q": ""}) is None


def test_new_words_need_the_model_and_known_words_do_not(monkeypatch):
    from studio import subjects
    from studio.analysis import Clip
    assert not search.needs_model("zebra")                          # the fake model knows every text
    monkeypatch.setattr(subjects.text, "missing", lambda prompts: list(prompts))
    assert search.needs_model("zebra")
    monkeypatch.setattr(Clip, "_instance", None)
    assert not search.model_loaded()
    monkeypatch.setattr(Clip, "_instance", object())
    assert search.model_loaded()


def test_new_words_are_embedded_as_a_photo_caption(monkeypatch):
    from studio import subjects
    computed = []
    monkeypatch.setattr(subjects.text, "compute", computed.extend)
    search.embed("lions sleeping")
    assert computed == ["a photo of lions sleeping"] + search.NEUTRAL  # (once: see clearly_shown)


# ---------- Does any photo clearly show the words? ----------

def test_nothing_is_listed_when_no_photo_clearly_shows_the_words(setup):
    project, _, picking = setup
    assert keys(picking, project, q="giraffe") == []          # only the closest would be found
    assert keys(picking, project, q="giraffe", more="1") != []  # "Show the closest photos anyway"
    _, data = picking.main_page(project, {"q": "giraffe"})
    assert data["clear"] is False
    _, data = picking.main_page(project, {"q": "zebra"})
    assert data["clear"] is True


@pytest.mark.parametrize("fit, neutral, clear", [
    (0.30, 0.20, True),    # fits the words 0.10 better than "a photo": shows them
    (0.17, 0.18, False),   # "sunset" in a living room: fits "a photo" as well (-0.012 on real photos)
    (0.251, 0.20, True),   # just enough (CLEAR_LIFT 0.05)
    (0.249, 0.20, False),
])
def test_a_photo_clearly_shows_the_words_when_they_fit_better_than_a_caption_that_says_nothing(
        monkeypatch, fit, neutral, clear):
    from studio import subjects
    monkeypatch.setattr(subjects.text, "describe", lambda prompts: np.array([1.0, 0.0]))  # every neutral caption
    embeddings = np.array([[neutral, 0.0], [0.0, 0.0]])  # photo 0 fits "a photo" this much
    assert search.clearly_shown(embeddings, [0, 1], np.array([fit, 0.0])) is clear


def test_no_photos_show_nothing():
    assert search.clearly_shown(np.zeros((0, 2)), [], np.zeros(0)) is False
