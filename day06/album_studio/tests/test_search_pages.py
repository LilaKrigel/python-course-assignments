"""The search on the web pages of step 2 (studio/server.py and templates/steps/pick_photos*.html).

The pages are requested through Flask's test client, as a browser would, with the made-up trip of
test_pick_photos.py and the fake image model (conftest.py): no server, no photos, no model.
"""
import re

import pytest

from conftest import set_groups
from studio import search, server
from studio.steps import STEPS_BY_ID
from test_pick_photos import HERD, LIONS, PEOPLE_GROUP, VIEW_GROUP, trip


@pytest.fixture
def client(new_project, monkeypatch):
    """The app with the trip open: lions (0-2), people (3-4), a view (5) and a herd of
    wildebeest (6-17) with zebras in photos 10 and 11."""
    project = new_project(trip())
    set_groups(project, STEPS_BY_ID["group"], [LIONS, PEOPLE_GROUP, VIEW_GROUP, HERD])
    monkeypatch.setitem(server.current, "project", project)
    monkeypatch.setitem(server.current, "job", None)
    monkeypatch.setattr(STEPS_BY_ID["pick"], "job", None)
    return server.app.test_client()


def page(client, url):
    response = client.get(url)
    assert response.status_code == 200, f"{url}: {response.status_code} {response.headers.get('Location')}"
    return response.get_data(as_text=True)


def words(html):
    """The page's text without tags, spaces tidied."""
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def cards(html):
    return len(re.findall(r'class="card pick-card', html))


def test_before_a_search_examples_are_offered(client):
    html = page(client, "/step/pick")
    assert 'id="search"' in html and 'name="q"' in html
    assert "Try:" in words(html) and 'href="/step/pick?q=sunset"' in html


def test_a_search_shows_the_matching_groups(client):
    html = page(client, "/step/pick?q=zebra")
    assert 'value="zebra"' in html                       # the words stay in the box
    assert "1 group match “zebra”, best first." in words(html)
    assert cards(html) == 1 and "2 of 12" in html        # the herd, by its 2 zebra photos
    assert re.search(r'class="on" aria-current="page">Best match', html)
    assert 'href="/step/pick">Clear</a>' in html


def test_show_more_and_show_only_the_best(client):
    assert 'href="/step/pick?q=zebra&amp;more=1">Show more' in page(client, "/step/pick?q=zebra")
    assert 'href="/step/pick?q=zebra">Show only the best' in page(client, "/step/pick?q=zebra&more=1")


def test_the_words_are_shown_safely(client):
    html = page(client, "/step/pick?q=" + "<b>lion</b>")
    assert "<b>lion</b>" not in html and "&lt;b&gt;lion&lt;/b&gt;" in html


def test_words_that_are_not_english_get_a_note(client):
    assert "understands English" in words(page(client, "/step/pick?q=שקיעה"))


def test_nothing_matches_inside_a_subject(client):
    html = page(client, "/step/pick?q=people&subject=lion")
    assert cards(html) == 0 and "Nothing of Lion matches “people”." in words(html)
    assert 'href="/step/pick?q=people">Search all subjects' in html


def test_an_opened_group_shows_its_matching_photos(client):
    html = page(client, "/step/pick/group/6?q=zebra")
    assert "“zebra” 2 of 12 photos" in words(html) and cards(html) == 2
    html = page(client, "/step/pick/group/6?q=zebra&all=1")
    assert cards(html) == 12


def test_recent_searches_are_offered(client):
    page(client, "/step/pick?q=zebra")
    html = page(client, "/step/pick")
    assert "Recent:" in words(html) and 'href="/step/pick?q=zebra"' in html


def test_the_first_search_shows_the_progress_page(client, monkeypatch):
    embedded = []
    monkeypatch.setattr(search, "needs_model", lambda query: query not in embedded)
    monkeypatch.setattr(search, "model_loaded", lambda: False)
    monkeypatch.setattr(search, "embed", embedded.append)
    response = client.get("/step/pick?q=zebra")
    assert response.status_code == 302 and response.headers["Location"].endswith("/progress")
    server.current["job"].thread.join(5)
    response = client.get("/progress")
    assert response.status_code == 302 and response.headers["Location"].endswith("/step/pick?q=zebra")
    assert embedded == ["zebra"] and cards(page(client, "/step/pick?q=zebra")) > 0


def test_words_that_no_photo_clearly_shows(client):
    """"Sunset" in a folder without sunsets found living rooms in warm light: now the page says that
    no photo clearly shows it, and lists the closest photos only when asked."""
    html = page(client, "/step/pick?q=giraffe")  # the fake model knows no giraffes
    assert cards(html) == 0
    assert "No photo clearly shows “giraffe”: your photos probably have none." in words(html)
    assert 'href="/step/pick?q=giraffe&amp;more=1">Show the closest photos anyway' in html
    html = page(client, "/step/pick?q=giraffe&more=1")
    assert cards(html) > 0
    assert "No photo clearly shows “giraffe”: these" in words(html) and "are only the closest." in words(html)
    assert 'href="/step/pick?q=giraffe">Hide them' in html
