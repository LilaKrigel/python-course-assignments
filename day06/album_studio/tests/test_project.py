"""Saving the user's choices safely (studio/project.py)."""
import json

import pytest

from studio.project import Project


def project_at(path):
    """A Project whose choices are saved at path (without a photo folder around it)."""
    project = Project.__new__(Project)
    project.state_file = path
    project.state = project.load_state()
    return project


def test_choices_are_saved_and_read_back(tmp_path):
    project = project_at(tmp_path / "project.json")
    project.step_state("pick")["picked"] = ["a.jpg"]
    project.save()
    assert project_at(tmp_path / "project.json").state == {"steps": {"pick": {"picked": ["a.jpg"]}}}


def test_a_new_project_starts_empty(tmp_path):
    project = project_at(tmp_path / "project.json")
    assert project.state == {"steps": {}}
    assert project.step_state("group") == {} and "group" in project.state["steps"]


def test_each_save_keeps_the_previous_version_and_no_temporary_file(tmp_path):
    path = tmp_path / "project.json"
    project = project_at(path)
    project.step_state("pick")["target"] = 10
    project.save()
    project.step_state("pick")["target"] = 20
    project.save()
    assert json.loads(path.read_text())["steps"]["pick"]["target"] == 20
    assert json.loads((tmp_path / "project.json.bak").read_text())["steps"]["pick"]["target"] == 10
    assert not (tmp_path / "project.json.tmp").exists()


def test_a_damaged_file_falls_back_to_the_backup(tmp_path):
    (tmp_path / "project.json").write_text('{"steps": {"pick": {"picked": ["a.jp')  # cut off mid-save
    (tmp_path / "project.json.bak").write_text('{"steps": {"pick": {"picked": []}}}')
    assert project_at(tmp_path / "project.json").state == {"steps": {"pick": {"picked": []}}}


def test_damaged_and_no_backup_starts_empty_instead_of_crashing(tmp_path):
    (tmp_path / "project.json").write_text("not json")
    assert project_at(tmp_path / "project.json").state == {"steps": {}}


# ---------- A planned step (studio/steps/base.py) ----------

def test_a_planned_step_shows_its_description_and_can_be_finished(tmp_path, monkeypatch):
    from studio import project as project_module
    from studio.steps.base import PlannedStep
    monkeypatch.setattr(project_module, "RECENT_FILE", tmp_path / "recent.json")
    project = Project(tmp_path)
    step = PlannedStep("print", "Print a book", "Order a printed book.", "Choose a size and order a printed book.")
    assert step.info(project) == {"id": "print", "title": "Print a book",
                                  "description": "Choose a size and order a printed book.", "planned": True,
                                  "summary": "", "done": False}
    assert step.page(project, None, {}) == ("steps/planned.html", {}) and step.get(project) == {}
    with pytest.raises(LookupError):
        step.page(project, "anything", {})
    assert step.form_action(project, "complete", {}) == ""
    assert step.is_done(project)


# ---------- The time left on the progress page (studio/project.py) ----------

def test_the_time_left_does_not_count_loading_the_model(monkeypatch):
    """After a restart the image model took two minutes to load; then 16 photos every 10 seconds.
    Counting the loading time, "Reading photos (32 of 1148)" said 81 minutes instead of 12."""
    from types import SimpleNamespace

    from studio import project as project_module
    from studio.project import Job
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(project_module, "time", SimpleNamespace(time=lambda: clock.now))
    job = Job("Getting to know your photos", lambda progress: None)
    job.progress(0, 1148, "Loading the image model...")
    assert job.eta is None
    started = clock.now
    clock.now = 1130                                 # the model loaded, the first 16 photos read
    job.progress(16, 1148, "Reading photos (16 of 1148)", started)
    assert job.eta is None                           # too early to say
    clock.now = 1140
    job.progress(32, 1148, "Reading photos (32 of 1148)", started)
    assert job.eta == pytest.approx(10 / 16 * (1148 - 32))  # 12 minutes, at the real speed
    job.progress(0, 0, "Loading the subject detector...")
    assert job.eta is None                           # not the estimate of the stage before
    clock.now = 1200
    job.progress(1, 1148, "Checking focus (1 of 1148)", 1190)
    assert job.eta is None                           # a new stage starts again
