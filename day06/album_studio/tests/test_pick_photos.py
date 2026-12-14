"""Step 2, picking photos (studio/steps/pick_photos.py)."""
import logging
import threading

import pytest
from werkzeug.datastructures import MultiDict

from conftest import DAY, LION, PEOPLE, UNKNOWN_ANIMAL, VIEW, WILDEBEEST, ZEBRA, photo, set_groups
from studio import subjects

LIONS, PEOPLE_GROUP, VIEW_GROUP = [0, 1, 2], [3, 4], [5]
HERD = list(range(6, 18))  # 12 photos: wildebeest, with 2 zebra photos (10, 11) and 1 unknown animal (12)


def trip(zebras=(10, 11)):
    photos = [{"emb": photo(*LION), "sharpness": s} for s in (100, 300, 200)]   # photo 1 is the sharpest
    photos += [{"emb": photo(*PEOPLE)}, {"emb": photo(*PEOPLE)}, {"emb": photo(*VIEW)}]
    for i in HERD:  # the herd on day 2
        contents = ZEBRA if i in zebras else UNKNOWN_ANIMAL if i == 12 else WILDEBEEST
        photos.append({"emb": photo(*contents), "taken": DAY + 10 * i})
    return photos


@pytest.fixture
def setup(new_project, steps):
    """The trip's project, its 4 groups, and the steps."""
    project = new_project(trip())
    grouping, picking, _ = steps
    set_groups(project, grouping, [LIONS, PEOPLE_GROUP, VIEW_GROUP, HERD])
    return project, grouping, picking


def card(picking, project, key):
    return next(c for c in picking.cards(project) if c["key"] == key)


def settings(**changes):
    return {"subject": "", "show": "all", "order": "time", **changes}


# ---------- Cards and their subjects ----------

def test_one_card_per_group_with_its_subject(setup):
    project, _, picking = setup
    assert [(c["key"], c["subject"]) for c in picking.cards(project)] == \
        [(0, "lion"), (3, "people"), (5, "views"), (6, "wildebeest")]


def test_a_card_shows_the_best_photo_until_one_is_picked(setup):
    project, _, picking = setup
    assert card(picking, project, 0)["cover"] == 1
    picking.action(project, "pick", {"photo": 2, "on": True})
    assert card(picking, project, 0)["cover"] == 2


def test_a_large_group_also_lists_the_other_subject_its_photos_show(setup):
    project, _, picking = setup
    herd = card(picking, project, 6)
    assert sorted(herd["minor"]) == ["zebra"] and sorted(herd["minor"]["zebra"]) == [10, 11]
    assert herd["labels"][10] == "zebra" and herd["labels"][12] == "wildebeest"  # "other animals" says nothing


def test_one_photo_of_another_subject_is_not_enough(new_project, steps):
    project = new_project(trip(zebras=(10,)))
    grouping, picking, _ = steps
    set_groups(project, grouping, [LIONS, PEOPLE_GROUP, VIEW_GROUP, HERD])
    assert card(picking, project, 6)["minor"] == {}


def test_a_corrected_group_has_one_subject(setup):
    project, _, picking = setup
    picking.action(project, "set_subject", {"group": 6, "subject": "wildebeest"})
    assert card(picking, project, 6)["minor"] == {}


# ---------- Picking ----------

def test_picks_are_saved_by_file_name_and_counted(setup):
    project, _, picking = setup
    picking.action(project, "pick", {"photo": 4, "on": True})
    picking.action(project, "pick", {"photo": 10, "on": True})
    assert project.step_state("pick")["picked"] == ["p04.jpg", "p10.jpg"]
    assert picking.picked_count(project) == 2 and picking.summary(project) == "2 picked"
    picking.action(project, "pick", {"photo": 4, "on": False})
    assert picking.picked_count(project) == 1


def test_a_photo_hidden_in_step_1_leaves_the_album_and_comes_back(setup):
    project, grouping, picking = setup
    picking.action(project, "pick", {"photo": 0, "on": True})
    grouping.action(project, "reject", {"photo": 0, "on": True})
    assert picking.picked_count(project) == 0
    grouping.action(project, "reject", {"photo": 0, "on": False})
    assert picking.picked_count(project) == 1


def test_picks_and_corrections_survive_regrouping(setup):
    project, grouping, picking = setup
    picking.action(project, "pick", {"photo": 1, "on": True})
    picking.action(project, "set_subject", {"group": 3, "subject": "views"})
    grouping.action(project, "ungroup", {"photos": [4]})  # step 1 changes
    assert picking.picked_count(project) == 1
    assert card(picking, project, 3)["subject"] == "views"


# ---------- Hiding (not interesting), with Undo ----------

def test_hiding_a_group_takes_it_and_its_picks_out_and_undo_brings_them_back(setup):
    project, _, picking = setup
    picking.action(project, "pick", {"photo": 1, "on": True})
    message, undo = picking.form_action(project, "hide", MultiDict({"group": "0", "hide": "1"}))
    assert message == "3 photos hidden · 1 picked photo left the album"
    assert card(picking, project, 0)["dismissed"] and picking.picked_count(project) == 0
    picking.form_action(project, "hide", MultiDict(undo))
    assert not card(picking, project, 0)["dismissed"] and picking.picked_count(project) == 1


def test_hiding_the_last_photo_of_a_group_hides_the_group(setup):
    project, _, picking = setup
    picking.form_action(project, "hide", MultiDict({"photo": "3"}))
    message, _ = picking.form_action(project, "hide", MultiDict({"photo": "4"}))
    assert message == "Photo hidden · that was the last one, so the whole group is hidden now"
    assert card(picking, project, 3)["dismissed"]


def test_hidden_groups_are_only_on_the_hidden_tab(setup):
    project, _, picking = setup
    picking.form_action(project, "hide", MultiDict({"group": "5", "hide": "1"}))
    keys = lambda s: [c["key"] for c, _ in picking.listing(project, s)["listed"]]  # noqa: E731
    assert 5 not in keys(settings())
    assert keys(settings(show="hidden")) == [5]


# ---------- Filters, order, and going through the groups ----------

def test_a_subject_filter_also_finds_the_photos_of_it_inside_a_large_group(setup):
    project, _, picking = setup
    listed = picking.listing(project, settings(subject="zebra"))["listed"]
    assert [(c["key"], focus) for c, focus in listed] == [(6, "zebra")]
    view = picking.card_view(project, listed[0][0], "zebra", settings(subject="zebra"))
    assert view["cover"] in (10, 11) and view["count_text"] == "2 of 12 photos"


def test_category_filters(setup):
    project, _, picking = setup
    keys = lambda subject: [c["key"] for c, _ in picking.listing(project, settings(subject=subject))["listed"]]  # noqa: E731
    assert keys("animals") == [0, 6]
    assert keys("people") == [3]
    assert keys("views") == [5]


def test_show_picked_and_not_picked(setup):
    project, _, picking = setup
    picking.action(project, "pick", {"photo": 5, "on": True})
    keys = lambda show: [c["key"] for c, _ in picking.listing(project, settings(show=show))["listed"]]  # noqa: E731
    assert keys("picked") == [5]
    assert keys("unpicked") == [0, 3, 6]


def test_previous_and_next_group_follow_the_list(setup):
    project, _, picking = setup
    s = settings()
    info = picking.listing(project, s)
    assert picking.neighbours(project, 3, s, info)[:3] == (0, 5, 2)    # before, after, position
    assert picking.neighbours(project, 0, s, info)[:2] == (None, 3)


def test_a_group_that_just_left_the_list_keeps_its_place(setup):
    # picked while showing "Not picked": Next still goes on from where it was
    project, _, picking = setup
    picking.action(project, "pick", {"photo": 4, "on": True})
    s = settings(show="unpicked")
    assert picking.neighbours(project, 3, s, picking.listing(project, s))[:2] == (0, 5)


# ---------- The forms: subjects, target, wrong input ----------

def test_correcting_a_subject_and_going_back(setup):
    project, _, picking = setup
    assert picking.form_action(project, "set_subject", MultiDict({"group": "3", "subject": "lion"})) \
        == "Subject set to Lion"
    assert card(picking, project, 3)["subject"] == "lion" and card(picking, project, 3)["corrected"]
    picking.form_action(project, "set_subject", MultiDict({"group": "3", "subject": ""}))
    assert card(picking, project, 3)["subject"] == "people"


def test_a_typed_animal_is_tidied_up(setup):
    project, _, picking = setup
    picking.form_action(project, "set_subject", MultiDict({"group": "0", "custom": "  Dung   BEETLE ", "subject": "zebra"}))
    assert card(picking, project, 0)["subject"] == "dung beetle"  # the typed name wins over the menu
    picking.form_action(project, "set_subject", MultiDict({"group": "0", "custom": "x" * 100}))
    assert len(card(picking, project, 0)["subject"]) == 40


def test_a_group_that_no_longer_exists_is_refused(setup):
    project, _, picking = setup
    with pytest.raises(KeyError, match="changed"):
        picking.action(project, "set_subject", {"group": 99, "subject": "lion"})


def test_reaching_the_target_is_announced(setup):
    project, _, picking = setup
    picking.form_action(project, "set_target", MultiDict({"target": "2"}))
    assert picking.form_action(project, "toggle_pick", MultiDict({"photo": "0"})) == ""
    assert picking.form_action(project, "toggle_pick", MultiDict({"photo": "3"})) == "That's 2 photos, your target."


@pytest.mark.parametrize("form, error", [
    ({"photo": "abc"}, "No such photo"), ({"photo": "999"}, "No such photo"),
])
def test_picking_a_photo_that_does_not_exist(setup, form, error):
    project, _, picking = setup
    with pytest.raises(ValueError, match=error):
        picking.form_action(project, "toggle_pick", MultiDict(form))


@pytest.mark.parametrize("value, error", [("ten", "whole number"), ("0", "at least 1")])
def test_a_wrong_target_is_refused(setup, value, error):
    project, _, picking = setup
    with pytest.raises(ValueError, match=error):
        picking.form_action(project, "set_target", MultiDict({"target": value}))


def test_labels_of_subjects_in_the_menu(setup):
    project, _, picking = setup
    _, data = picking.group_page(project, 0, {})
    animals = [value for value, _ in data["animal_options"]]
    assert animals[-1] == subjects.OTHER_ANIMALS and "lion" in animals
    assert [value for value, _ in data["other_options"]] == ["people", "views", "other"]


# ---------- The other orders, and cases found by branch coverage ----------

def keys_in(picking, project, **changes):
    return [c["key"] for c, _ in picking.listing(project, settings(**changes))["listed"]]


def test_by_subject_animals_first_then_people_and_views(setup):
    project, _, picking = setup
    assert keys_in(picking, project, order="subject") == [0, 6, 3, 5]  # lion, wildebeest, people, views
    _, data = picking.main_page(project, {"order": "subject"})
    assert [s["title"] for s in data["sections"]] == ["Lion", "Wildebeest", "People", "Views"]


def test_best_first_is_one_list_starting_with_the_sharpest_photo(setup):
    project, _, picking = setup
    assert keys_in(picking, project, order="quality")[0] == 0  # the lions: photo 1 is the sharpest of all
    _, data = picking.main_page(project, {"order": "quality"})
    assert len(data["sections"]) == 1 and data["sections"][0]["title"] == ""


def test_an_unknown_show_value_shows_all(setup):
    _, _, picking = setup
    assert picking.settings({"show": "nonsense"})["show"] == "all"


def test_a_group_with_several_picks_says_so(setup):
    project, _, picking = setup
    picking.action(project, "pick", {"photo": 0, "on": True})
    picking.action(project, "pick", {"photo": 2, "on": True})
    view = picking.card_view(project, card(picking, project, 0), "lion", settings())
    assert view["count_text"] == "♥ 2 · 3 photos" and view["picked"] == 2


@pytest.mark.parametrize("view", ["group/99", "group/abc", "nonsense"])
def test_a_page_that_does_not_exist(setup, view):
    project, _, picking = setup
    with pytest.raises(LookupError):
        picking.page(project, view, {})


def test_a_hidden_group_has_no_neighbours_in_the_list(setup):
    project, _, picking = setup
    picking.form_action(project, "hide", MultiDict({"group": "5", "hide": "1"}))
    s = settings()
    assert picking.neighbours(project, 5, s, picking.listing(project, s)) == (None, None, None, 3)


def test_a_group_opened_from_a_subject_shows_only_those_photos(setup):
    project, _, picking = setup
    _, data = picking.group_page(project, 6, {"subject": "zebra"})
    assert [p["id"] for p in data["photos"]] == [10, 11] and data["only"] == "Zebra"
    _, data = picking.group_page(project, 6, {"subject": "zebra", "all": "1"})
    assert len(data["photos"]) == 12 and data["only"] == ""


def test_hiding_a_group_twice_or_showing_a_group_with_nothing_hidden(setup):
    project, _, picking = setup
    picking.form_action(project, "hide", MultiDict({"group": "5", "hide": "1"}))
    assert picking.form_action(project, "hide", MultiDict({"group": "5", "hide": "1"})) == "This group is already hidden"
    assert picking.form_action(project, "hide", MultiDict({"group": "0", "hide": "0"})) == "Nothing is hidden in this group"


@pytest.mark.parametrize("form, error", [
    ({"group": "99"}, KeyError), ({"photos": "1,abc"}, ValueError), ({"photos": "1,999"}, ValueError),
    ({"photo": ""}, ValueError),
])
def test_hiding_something_that_does_not_exist(setup, form, error):
    project, _, picking = setup
    with pytest.raises(error):
        picking.form_action(project, "hide", MultiDict(form))


def test_hiding_two_picked_photos(setup):
    project, _, picking = setup
    picking.action(project, "pick", {"photo": 0, "on": True})
    picking.action(project, "pick", {"photo": 1, "on": True})
    message, undo = picking.form_action(project, "hide", MultiDict({"photos": "0,1"}))
    assert message == "2 photos hidden · 2 picked photos left the album" and undo["hide"] == "0"


def test_the_target_can_be_removed(setup):
    project, _, picking = setup
    picking.form_action(project, "set_target", MultiDict({"target": "20"}))
    picking.form_action(project, "set_target", MultiDict({"target": ""}))
    assert picking.get(project)["target"] is None


def test_an_unknown_action_is_refused(setup):
    project, _, picking = setup
    with pytest.raises(KeyError, match="no action 'nonsense'"):
        picking.action(project, "nonsense", {})


def test_the_first_visit_learns_the_subjects_while_the_progress_page_is_shown(setup, monkeypatch):
    project, _, picking = setup
    learned, release = [], threading.Event()

    def compute(prompts):
        release.wait(5)
        learned.extend(prompts)
    monkeypatch.setattr(subjects.text, "missing", lambda prompts: list(prompts))  # nothing learned yet
    monkeypatch.setattr(subjects.text, "compute", compute)
    job = picking.prepare(project, {})
    assert job.title == "Recognising what's in your photos"
    assert picking.prepare(project, {}) is job  # asked again while it runs: the same job
    release.set()
    job.thread.join(5)
    assert job.finished and job.error is None and learned == subjects.all_prompts()


def test_nothing_to_show_before_the_photos_are_read(setup, steps):
    project, grouping, picking = setup
    project.library = None
    assert picking.summary(project) == grouping.summary(project) == steps[2].summary(project) == ""


def test_the_results_are_the_same_with_the_log_off(setup, steps, monkeypatch):
    """Some values are only worked out for the debug log; switched off, nothing else changes."""
    project, _, picking = setup
    export = steps[2]
    picking.action(project, "pick", {"photo": 1, "on": True})
    results = lambda: (picking.get(project), keys_in(picking, project, q="zebra"), export.get(project))  # noqa: E731
    with_log = results()
    for name in ("studio.steps.pick_photos", "studio.search", "studio.steps.export"):
        monkeypatch.setattr(logging.getLogger(name), "isEnabledFor", lambda level: False)
    assert results() == with_log


def test_groups_of_the_same_subject_share_a_section(new_project, steps):
    project = new_project(trip())
    grouping, picking, _ = steps
    set_groups(project, grouping, [[0, 1], [2], PEOPLE_GROUP, VIEW_GROUP, HERD])  # the lions in 2 groups
    _, data = picking.main_page(project, {"order": "subject"})
    assert [(s["title"], len(s["cards"])) for s in data["sections"]] == \
        [("Lion", 2), ("Wildebeest", 1), ("People", 1), ("Views", 1)]


def test_a_wrong_group_or_button_in_step_2(setup):
    project, _, picking = setup
    with pytest.raises(ValueError, match="No such group"):
        picking.form_action(project, "set_subject", MultiDict({"group": "abc", "subject": "lion"}))
    with pytest.raises(KeyError, match="no action 'nonsense'"):
        picking.form_action(project, "nonsense", MultiDict())


# ---------- Remembering the subjects (found by the efficiency test) ----------

@pytest.fixture
def recognitions(monkeypatch):
    """Counts how often the subjects are worked out (each time: the groups, then the photos of the herd)."""
    calls = []
    real = subjects.recognise
    monkeypatch.setattr(subjects, "recognise", lambda embeddings, groups: calls.append(groups) or real(embeddings, groups))
    return calls


def test_the_subjects_are_worked_out_once_for_every_page(setup, recognitions):
    project, _, picking = setup
    first = picking.cards(project)
    for _ in range(3):
        picking.main_page(project, {})
        assert picking.cards(project) == first
    assert len(recognitions) == 2


def test_the_subjects_are_worked_out_again_when_the_groups_change(setup, recognitions):
    project, grouping, picking = setup
    picking.cards(project)                                    # 2: the groups, and the herd photo by photo
    grouping.action(project, "ungroup", {"photos": [4]})      # step 1 splits the people
    assert [c["key"] for c in picking.cards(project)] == [0, 3, 4, 5, 6]
    assert len(recognitions) == 3                             # the herd is as before: remembered
    grouping.action(project, "reject", {"photo": 12, "on": True})  # a photo of the herd is hidden as bad
    assert 12 not in card(picking, project, 6)["all"]
    assert len(recognitions) == 5                             # the groups and the herd changed
    grouping.action(project, "merge", {"groups": [1, 2]})     # everything back as it was
    grouping.action(project, "reject", {"photo": 12, "on": False})
    assert [c["key"] for c in picking.cards(project)] == [0, 3, 5, 6]
    assert len(recognitions) == 5                             # still remembered


def test_another_folder_has_its_own_subjects(new_project, steps, recognitions):
    grouping, picking, _ = steps
    project = new_project(trip())
    set_groups(project, grouping, [LIONS, PEOPLE_GROUP, VIEW_GROUP, HERD])
    picking.cards(project)
    project = new_project(trip(zebras=()))  # the same file names, other photos
    set_groups(project, grouping, [LIONS, PEOPLE_GROUP, VIEW_GROUP, HERD])
    assert card(picking, project, 6)["minor"] == {} and len(recognitions) == 4


def test_only_the_last_few_groupings_are_remembered(setup, recognitions, monkeypatch):
    from studio.steps import pick_photos
    project, _, picking = setup
    monkeypatch.setattr(pick_photos, "MAX_REMEMBERED", 2)
    for groups in ([[0], [1]], [[0]], [[1]]):
        picking.recognise(project.library, groups)
    assert len(picking.recognised_before["results"]) == 2
    picking.recognise(project.library, [[0], [1]])  # the oldest was forgotten: worked out again
    assert len(recognitions) == 4



def test_pages_asked_at_the_same_time_share_the_remembered_subjects_safely(setup, monkeypatch):
    """The server answers requests in parallel threads; forgetting the oldest result in two threads
    at once could fail (KeyError, so an error page). So the remembered results change under a lock:
    it is held while they are worked out and stored. (Hitting the race itself is too rare to test.)"""
    project, _, picking = setup
    held = []
    monkeypatch.setattr(subjects, "recognise",
                        lambda embeddings, groups: held.append(picking.recognising.locked()) or [None] * len(groups))
    picking.recognise(project.library, [[0]])
    assert held == [True] and not picking.recognising.locked()
