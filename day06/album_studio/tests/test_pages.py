"""The web pages of the app (studio/server.py and templates/): opening and closing a folder, the
progress page, the pages and buttons of step 1 (group similar photos) and step 3 (arrange and
export), and the photos themselves.

The pages are requested through Flask's test client, as a browser would, without starting a
server. The photos are made up (conftest.py), with tiny real image files where a page sends
the file itself (thumbnails, large photos, the exported album).
"""
import html as html_text
import os
import re
import subprocess
import threading
import time
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from conftest import DAY, LION, PEOPLE, VIEW, make_library, photo, set_groups
from studio import project as project_module
from studio import server
from studio.project import Job, Project
from studio.steps import STEPS_BY_ID
from studio.steps.export import FOLDER_NAME, PAGE_NAME

GROUP, PICK, EXPORT = STEPS_BY_ID["group"], STEPS_BY_ID["pick"], STEPS_BY_ID["export"]
LIONS = [0, 1, 2]  # a stack of 3 lion photos; photo 1 is the sharpest


def trip():
    """Lions (0-2), people (3), a blurry view (4, hidden by step 1) on day 1; people (5) on day 2."""
    return [{"emb": photo(*LION), "sharpness": 100}, {"emb": photo(*LION), "sharpness": 300},
            {"emb": photo(*LION), "sharpness": 200}, {"emb": photo(*PEOPLE), "taken": 100},
            {"emb": photo(*VIEW), "taken": 200, "sharpness": 5}, {"emb": photo(*PEOPLE), "taken": DAY}]


def jpeg(path, size=(400, 300), seed=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    pixels = np.random.default_rng(seed).integers(0, 255, (size[1], size[0], 3), dtype=np.uint8)
    Image.fromarray(pixels).save(path, quality=85)


@pytest.fixture
def no_jobs(monkeypatch):
    """No folder open and no background job: the app as it starts."""
    monkeypatch.setitem(server.current, "project", None)
    monkeypatch.setitem(server.current, "job", None)
    monkeypatch.setattr(PICK, "job", None)
    monkeypatch.setattr(EXPORT, "job", None)


@pytest.fixture
def project(new_project, no_jobs, monkeypatch):
    """The trip open in the app, in 4 groups (lions, people, view, people), with real image files
    for every photo and thumbnail."""
    project = new_project(trip())
    for i in range(len(project.library)):
        jpeg(project.library.path(i), seed=i)
        jpeg(project.library.thumb_path(i), size=(120, 90), seed=i)
    set_groups(project, GROUP, [LIONS, [3], [4], [5]])
    monkeypatch.setitem(server.current, "project", project)
    return project


@pytest.fixture
def client():
    return server.app.test_client()


def page(client, url):
    response = client.get(url)
    assert response.status_code == 200, f"{url}: {response.status_code} {response.headers.get('Location')}"
    return response.get_data(as_text=True)


def press(client, url, **form):
    """A button press (a form post); returns the page the browser is sent to, with its message."""
    response = client.post(url, data=form, follow_redirects=True)
    assert response.status_code == 200
    return words(response.get_data(as_text=True))


def goes_to(response):
    assert response.status_code == 302, response.status_code
    return response.headers["Location"]


def words(html):
    """The page's text without tags, spaces tidied."""
    return " ".join(html_text.unescape(re.sub(r"<[^>]+>", " ", html)).split())


def wait_for(job):
    job.thread.join(5)
    assert job.finished


# ---------- Opening and closing a folder ----------

def test_the_welcome_page_lists_recent_folders(tmp_path, no_jobs, monkeypatch, client):
    monkeypatch.setattr(project_module, "RECENT_FILE", tmp_path / "recent_folders.json")
    (tmp_path / "Kenya 2024").mkdir()
    Project(tmp_path / "Kenya 2024")  # opening a folder remembers it
    html = page(client, "/")
    assert "Make an album from your photos" in html and "Recent folders" in html and "Kenya 2024" in html


def test_the_logo_leads_to_the_first_page_also_while_a_folder_is_open(project, client):
    assert 'class="brand" href="/folders"' in page(client, "/step/group")
    html = page(client, "/folders")
    assert "Make an album from your photos" in html and "Choose photo folder" in html
    assert f"Continue with {project.folder.name}" in words(html) and 'href="/"' in html
    assert server.current["project"] is project  # nothing was closed
    assert goes_to(client.get("/")) == "/step/group"  # Continue: back to the steps


def test_the_first_page_without_an_open_folder_has_nothing_to_continue(no_jobs, client):
    assert "Continue with" not in page(client, "/folders")


def test_a_folder_that_does_not_exist_is_refused(tmp_path, no_jobs, client):
    text = press(client, "/open", folder=str(tmp_path / "missing"))
    assert "Folder not found" in text and server.current["project"] is None


def test_opening_a_folder_analyses_it_then_shows_step_1(tmp_path, no_jobs, monkeypatch, client):
    monkeypatch.setattr(project_module, "RECENT_FILE", tmp_path / "recent_folders.json")
    monkeypatch.setattr(project_module, "analyse", lambda folder, progress: make_library(folder, trip()))
    (tmp_path / "trip").mkdir()
    assert goes_to(client.post("/open", data={"folder": f'"{tmp_path / "trip"}"'})) == "/progress"  # quotes are removed
    wait_for(server.current["job"])
    assert goes_to(client.get("/progress")) == "/"
    assert goes_to(client.get("/")) == "/step/group"
    assert len(server.current["project"].library) == 6


def test_a_folder_that_cannot_be_analysed_goes_back_to_the_welcome_page(tmp_path, no_jobs, monkeypatch, client):
    monkeypatch.setattr(project_module, "RECENT_FILE", tmp_path / "recent_folders.json")

    def fails(folder, progress):
        raise OSError("disk unplugged")
    monkeypatch.setattr(project_module, "analyse", fails)
    client.post("/open", data={"folder": str(tmp_path)})
    wait_for(server.current["job"])
    response = client.get("/progress", follow_redirects=True)
    assert "Getting to know your photos failed: OSError: disk unplugged" in words(response.get_data(as_text=True))
    assert server.current["project"] is None


def test_the_progress_page_while_the_photos_are_read(project, client):
    release = threading.Event()

    def work(progress):
        progress(10, 40, "Reading photos (10 of 40)", time.time() - 5)
        release.wait(5)
    server.current["job"] = job = Job("Getting to know your photos", work)
    try:
        for _ in range(100):  # until the job has reported its progress
            if job.done:
                break
            time.sleep(0.01)
        text = words(page(client, "/progress"))
        assert "Getting to know your photos" in text and "Reading photos (10 of 40)" in text
    finally:
        release.set()


def test_a_failed_step_job_goes_back_to_step_1(project, client):
    def fails(progress):
        raise RuntimeError("no model")
    job = Job("Searching for “sunset”", fails)
    job.next_page = "/step/pick?q=sunset"
    server.current["job"] = job
    wait_for(job)
    response = client.get("/progress")
    assert goes_to(response) == "/step/group"
    assert "Searching for “sunset” failed: RuntimeError: no model" in words(page(client, "/step/group"))


def test_the_progress_page_without_a_job_goes_to_the_start(no_jobs, client):
    assert goes_to(client.get("/progress")) == "/"


def folder_window(monkeypatch, stdout="", returncode=0):
    """The folder window's program is not started: it 'returns' stdout (the folder chosen)."""
    monkeypatch.setattr(server.subprocess, "run", lambda *args, **kwargs:
                        subprocess.CompletedProcess(args, returncode, stdout=stdout, stderr=""))


@pytest.mark.parametrize("chosen, expected", [("", "/"), ("trip", "/progress")])
def test_choosing_a_folder_in_the_folder_window(tmp_path, no_jobs, monkeypatch, client, chosen, expected):
    monkeypatch.setattr(project_module, "RECENT_FILE", tmp_path / "recent_folders.json")
    monkeypatch.setattr(project_module, "analyse", lambda folder, progress: make_library(folder, trip()))
    (tmp_path / "trip").mkdir()
    folder_window(monkeypatch, str(tmp_path / chosen) if chosen else "")
    assert goes_to(client.post("/pick-folder")) == expected
    if chosen:
        wait_for(server.current["job"])
        assert server.current["project"].folder.name == "trip"


def test_a_folder_window_that_cannot_be_opened(no_jobs, monkeypatch, client):
    folder_window(monkeypatch, returncode=1)  # e.g. Python without tkinter
    assert "could not be opened" in press(client, "/pick-folder")

    def no_python(*args, **kwargs):
        raise OSError("not found")
    monkeypatch.setattr(server.subprocess, "run", no_python)
    assert "could not be opened" in press(client, "/pick-folder")
    assert server.current["project"] is None


def test_the_folder_window_runs_in_a_program_of_its_own(monkeypatch):
    """tkinter failed in the server's threads ("main thread is not in main loop"), so the window
    runs in a separate Python process. Here a stand-in program 'chooses' a folder with a Hebrew
    name, asked from several threads at once, as the server does."""
    monkeypatch.setattr(server, "FOLDER_WINDOW", 'print("C:/Photos/טיול לאפריקה", end="")')
    answers = []
    threads = [threading.Thread(target=lambda: answers.append(server.ask_folder())) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert answers == ["C:/Photos/טיול לאפריקה"] * 3


def test_closing_the_folder(project, client):
    assert goes_to(client.post("/close")) == "/"
    assert server.current["project"] is None


def test_the_steps_wait_for_the_photos(project, client):
    project.library = None  # still being analysed
    assert goes_to(client.get("/step/group")) == "/progress"
    assert goes_to(client.post("/step/group/do/regroup")) == "/progress"
    server.current["project"] = None  # no folder open
    assert goes_to(client.get("/step/group")) == "/"


def test_an_unknown_step_is_not_found(project, client):
    assert client.get("/step/nonsense").status_code == 404


@pytest.mark.parametrize("seconds, text", [(3, "5 seconds"), (47, "45 seconds"), (600, "10 minutes")])
def test_time_left_is_rounded(seconds, text):
    assert server.duration(seconds) == text


# ---------- Step 1: group similar photos ----------

def cards(html):
    return len(re.findall(r'<div class="card[ "]', html))


def test_step_1_shows_the_groups_by_day_without_bad_photos(project, client):
    html = page(client, "/step/group")
    text = words(html)
    assert cards(html) == 3                                  # lions, people, people: the blurry view is hidden
    assert "Day 1 · Wed 16 Apr 2025" in text and "Day 2 · Thu 17 Apr 2025" in text
    assert "Hide blurry and bad photos" in text


@pytest.mark.parametrize("show, expected", [("stacks", 1), ("singles", 2), ("nonsense", 3)])
def test_step_1_shows_stacks_or_single_photos(project, client, show, expected):
    assert cards(page(client, f"/step/group?show={show}")) == expected


def test_step_1_warns_about_very_large_groups(new_project, no_jobs, monkeypatch, client):
    project = new_project([{"emb": photo(*LION), "taken": i} for i in range(35)])
    set_groups(project, GROUP, [list(range(35))])
    project.step_state("group")["settings"] = {"similarity": 0.85, "seconds": None}
    monkeypatch.setitem(server.current, "project", project)
    text = words(page(client, "/step/group"))
    assert "1 group has more than 30 photos" in text and "Try 88% within 2 min" in text


def test_an_opened_stack_shows_its_photos_best_first(project, client):
    html = page(client, "/step/group/stack/0")
    assert cards(html) == 3
    assert re.findall(r'data-list="stack" href="/photo/(\d)"', html) == ["1", "2", "0"]  # sharpest first


def test_a_stack_that_no_longer_exists(project, client):
    response = client.get("/step/group/stack/99", follow_redirects=True)
    assert "This group has changed. Open it again from the list." in words(response.get_data(as_text=True))


def test_a_page_that_does_not_exist(project, client):
    response = client.get("/step/group/nonsense", follow_redirects=True)
    assert "Page not found: nonsense" in words(response.get_data(as_text=True))


def test_the_review_page_lists_the_bad_photos(project, client):
    html = page(client, "/step/group/review")
    assert cards(html) == 1 and "p04.jpg" in html and "Blurry" in words(html)


def test_regrouping_with_the_sliders(project, client):
    press(client, "/step/group/do/regroup", similarity="0.95", seconds="any")
    assert project.step_state("group")["settings"] == {"similarity": 0.95, "seconds": None}
    assert "must be numbers" in press(client, "/step/group/do/regroup", similarity="much")


def test_hiding_a_photo_by_hand_and_showing_it_again(project, client):
    text = press(client, "/step/group/do/toggle_reject", photo="3")
    assert "Photo hidden · undo it in “review”" in text and project.step_state("group")["rejected"] == ["p03.jpg"]
    assert "The photo is shown again" in press(client, "/step/group/do/toggle_reject", photo="3")
    press(client, "/step/group/do/hide_problems", hide="0")
    assert "Photo marked as bad · hidden while the switch is on" in press(client, "/step/group/do/toggle_reject", photo="3")


def test_keeping_a_photo_the_checks_found_bad(project, client):
    assert "The photo is kept and shown" in press(client, "/step/group/do/toggle_keep", photo="4")
    assert cards(page(client, "/step/group")) == 4
    assert "The photo is hidden again" in press(client, "/step/group/do/toggle_keep", photo="4")


def test_the_switch_shows_all_photos(project, client):
    assert "All photos are shown" in press(client, "/step/group/do/hide_problems", hide="0")
    assert cards(page(client, "/step/group")) == 4
    assert "Blurry and bad photos are hidden" in press(client, "/step/group/do/hide_problems", hide=["0", "1"])


def test_merging_moving_and_undoing_by_hand(project, client):
    assert "Merged 2 groups into one" in press(client, "/step/group/do/merge", group=["3", "5"])
    assert "Tick two or more groups to merge them." in press(client, "/step/group/do/merge", group="0")
    assert "2 photos are now single" in press(client, "/step/group/do/ungroup", ticked=["0", "1"])
    assert "Moved 1 photo to a new group" in press(client, "/step/group/do/split", ticked="3")
    assert "Tick some of the photos, but not all of them." in press(client, "/step/group/do/split", ticked="4")
    assert project.step_state("group")["edited"]
    assert "Your changes by hand were undone" in press(client, "/step/group/do/undo_edits")
    assert not project.step_state("group")["edited"]


def test_a_button_without_an_action(project, client):
    assert "Step 'group' has no action 'nonsense'" in press(client, "/step/group/do/nonsense")


def test_after_a_button_the_browser_only_goes_back_to_a_page_of_the_app(project, client):
    url = "/step/group/do/hide_problems"
    assert goes_to(client.post(url, data={"hide": "0", "back": "/step/group?show=stacks"})) == "/step/group?show=stacks"
    assert goes_to(client.post(url, data={"hide": "0", "back": "//example.com/"})) == "/step/group"
    assert goes_to(client.post(url, data={"hide": "0", "back": "https://example.com/"})) == "/step/group"


def test_finishing_a_step_goes_to_the_next_one(project, client):
    assert goes_to(client.post("/step/group/do/complete")) == "/step/pick"
    assert project.step_state("group")["done"]
    assert goes_to(client.post("/step/export/do/complete", data={"back": "/step/export"})) == "/step/export"


# ---------- Step 3: arrange and export ----------

def pick(project, *ids):
    for i in ids:
        PICK.action(project, "pick", {"photo": i, "on": True})


def test_step_3_without_picks(project, client):
    assert "No photos picked yet." in words(page(client, "/step/export"))


def test_step_3_shows_the_album_in_order(project, client):
    pick(project, 5, 1, 3)
    text = words(page(client, "/step/export"))
    assert "3 photos will be saved" in text and "Not saved yet." in text
    assert text.index("Day 1 · Wed 16 Apr 2025") < text.index("Day 2 · Thu 17 Apr 2025")


def test_changing_the_order(project, client):
    pick(project, 5, 1, 3)
    press(client, "/step/export/do/set_order", order="subject")
    assert project.step_state("export")["order"] == "subject"
    assert "Unknown order." in press(client, "/step/export/do/set_order", order="by colour")


def test_the_album_page_to_print(project, client):
    pick(project, 1, 5)
    html = page(client, "/step/export/sheet")
    assert "Print or save as PDF" in html and f"<h1>{project.folder.name}</h1>" in html
    assert "/photo/1?size=1200" in html and "Lion · Wed 16 Apr 2025" in words(html)


def test_saving_the_album_and_opening_its_folder(project, client, monkeypatch):
    opened = []
    monkeypatch.setattr(os, "startfile", opened.append, raising=False)  # instead of opening Explorer
    pick(project, 1, 5)
    assert "Save the album first." in press(client, "/step/export/do/open_folder")
    press(client, "/step/export/do/export")
    wait_for(EXPORT.job)
    folder = project.folder / FOLDER_NAME
    assert sorted(p.name for p in folder.iterdir()) == ["001 p01.jpg", "002 p05.jpg", PAGE_NAME]
    sheet = (folder / PAGE_NAME).read_text(encoding="utf-8")
    assert 'src="001 p01.jpg"' in sheet  # the page shows the copies next to it
    assert "Last saved" in words(page(client, "/step/export"))
    press(client, "/step/export/do/open_folder")
    assert opened == [folder]


def test_the_folder_is_named_where_it_cannot_be_opened(project, client, monkeypatch):
    monkeypatch.delattr(os, "startfile", raising=False)  # not Windows
    pick(project, 1)
    press(client, "/step/export/do/export")
    wait_for(EXPORT.job)
    assert "The album is in" in press(client, "/step/export/do/open_folder")


# ---------- The photos ----------

def test_a_thumbnail_is_sent_and_may_be_kept_by_the_browser(project, client):
    response = client.get("/thumb/0")
    assert response.status_code == 200 and response.mimetype == "image/jpeg"
    assert "max-age=2592000" in response.headers["Cache-Control"]
    assert client.get("/thumb/99").status_code == 404


def test_a_large_photo_is_sent_at_the_size_asked_for(project, client):
    response = client.get("/photo/0?size=100")
    assert response.status_code == 200 and response.mimetype == "image/jpeg"
    assert max(Image.open(BytesIO(response.data)).size) == 100
    assert client.get("/photo/-1").status_code == 404


def test_pages_are_never_kept_by_the_browser(project, client):
    assert client.get("/step/group").headers["Cache-Control"] == "no-store"


# ---------- Found by branch coverage ----------

def test_a_message_with_an_undo_button(project, client):
    response = client.post("/step/pick/do/hide", data={"group": "0", "hide": "1"}, follow_redirects=True)
    html = response.get_data(as_text=True)
    assert "3 photos hidden" in words(html) and "Undo" in words(html)
    undo = re.search(r'<form class="toast undo" method="post" action="(.*?)">(.*?)</form>', html, re.S)
    fields = dict(re.findall(r'name="(\w+)" value="([^"]*)"', undo.group(2)))
    assert undo.group(1) == "/step/pick/do/hide" and fields["hide"] == "0"  # pressing Undo shows them again
    assert sorted(fields["photos"].split(",")) == ["0", "1", "2"]
    press(client, undo.group(1), **fields)                              # press Undo
    assert not PICK.cards(project)[0]["dismissed"]


def test_photos_are_not_sent_while_the_folder_is_read(project, client):
    project.library = None
    assert client.get("/thumb/0").status_code == 404
    assert client.get("/photo/0").status_code == 404
