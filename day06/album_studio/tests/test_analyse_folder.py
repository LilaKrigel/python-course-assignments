"""Analysing a photo folder (analyse() in studio/analysis.py): reading the photos, the cache in
.album_studio/, the slow checks that continue where they stopped, and running them in several
processes.

The photos are tiny real image files, but the image model (CLIP) and the subject detector are
replaced by fakes, so the tests take a second and need no model. The real models are checked by
the photo dataset (test_dataset.py, with --dataset).
"""
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from studio import analysis

DIM = 8


class FakeClip:
    """Stands in for the image model: every photo gets a made-up embedding, none looks blurry."""

    def __init__(self):
        self.embedded = 0

    def embed_images(self, images):
        self.embedded += len(images)
        rng = np.random.default_rng(self.embedded)
        return analysis.normalize(rng.normal(size=(len(images), DIM)))

    def blur_scores(self, embeddings):
        return np.zeros(len(embeddings))


class FakeDetector:
    """Stands in for the subject detector: the main subject is the middle of the photo."""

    def main_subject(self, img):
        mask = np.zeros((img.height, img.width), dtype=bool)
        mask[img.height // 4: 3 * img.height // 4, img.width // 4: 3 * img.width // 4] = True
        return mask


def no_model():
    raise AssertionError("the model was loaded, but everything should come from the cache")


def save_photo(path, seed, size=(600, 400)):
    pixels = np.random.default_rng(seed).integers(0, 255, (size[1], size[0], 3), dtype=np.uint8)
    Image.fromarray(pixels).save(path, quality=90)


@pytest.fixture
def folder(tmp_path):
    """3 photos, a damaged photo and a text file."""
    for i in range(3):
        save_photo(tmp_path / f"IMG_{i}.jpg", seed=i)
    (tmp_path / "damaged.jpg").write_bytes(b"not really a photo")
    (tmp_path / "notes.txt").write_text("not a photo")
    return tmp_path


@pytest.fixture
def clip(monkeypatch):
    """The fake models, and the slow checks in this process (one worker)."""
    fake = FakeClip()
    monkeypatch.setattr(analysis.Clip, "get", lambda: fake)
    monkeypatch.setattr(analysis.Subjects, "get", lambda: FakeDetector())
    monkeypatch.setattr(analysis, "SLOW_WORKERS", 1)
    return fake


def analyse(folder):
    """analyse(folder) -> (the Library, the progress messages it showed, without their numbers)."""
    messages = []
    library = analysis.analyse(folder, lambda done, total, message, started=None:
                               messages.append(message.split(" (")[0]))
    return library, messages


def test_every_photo_is_read_and_checked(folder, clip):
    library, messages = analyse(folder)
    assert library.files == ["IMG_0.jpg", "IMG_1.jpg", "IMG_2.jpg"] and library.broken == ["damaged.jpg"]
    assert clip.embedded == 3
    for step in ("Looking for photos...", "Loading the image model...", "Reading photos", "Checking exposure",
                 "Checking for blur...", "Loading the subject detector...", "Checking focus",
                 "Checking sharpness in detail"):
        assert step in messages
    assert all(library.thumb_path(i).exists() for i in range(3))
    assert np.allclose(library.subject_area, 0.25)          # the middle quarter of every photo
    assert np.all((library.subject_blur >= 0) & (library.subject_blur <= 1))
    assert np.all(np.isfinite(library.softness))
    assert np.all(library.sharpness > 100)                  # noise is full of fine detail


def test_the_second_time_everything_comes_from_the_cache(folder, clip, monkeypatch):
    first, _ = analyse(folder)
    monkeypatch.setattr(analysis.Clip, "get", no_model)
    monkeypatch.setattr(analysis.Subjects, "get", no_model)
    saved_at = (folder / analysis.STUDIO_DIR / "analysis.npz").stat().st_mtime_ns
    second, messages = analyse(folder)
    # no photo is read again, not even the damaged one (it is remembered); no model, no check
    assert messages == ["Looking for photos..."]
    assert second.files == first.files and second.broken == ["damaged.jpg"]
    assert (folder / analysis.STUDIO_DIR / "analysis.npz").stat().st_mtime_ns == saved_at  # not written again
    for field in analysis.FIELDS + analysis.SLOW_FIELDS:
        assert np.allclose(getattr(second, field), getattr(first, field), equal_nan=True), field


def test_only_a_new_photo_is_read(folder, clip):
    analyse(folder)
    save_photo(folder / "IMG_3.jpg", seed=3)
    library, _ = analyse(folder)
    assert len(library) == 4 and clip.embedded == 4  # 3 the first time, then only the new one


def test_the_slow_checks_continue_where_they_stopped(folder, clip, monkeypatch):
    """As if the app was closed during the sharpness check: one photo is not measured yet."""
    analyse(folder)
    cached = analysis.load_cache(folder)
    key = next(k for k in cached if k.startswith("IMG_1.jpg"))
    del cached[key]["softness"]
    analysis.save_cache(folder, cached)
    measured = []
    monkeypatch.setattr(analysis, "softness_of", lambda path: measured.append(path.name) or 0.5)
    library, messages = analyse(folder)
    assert measured == ["IMG_1.jpg"] and "Checking focus" not in messages
    assert library.softness[library.files.index("IMG_1.jpg")] == 0.5


def test_a_cache_of_another_image_model_is_not_used(folder, clip, monkeypatch):
    analyse(folder)
    assert len(analysis.load_cache(folder)) == 3
    monkeypatch.setattr(analysis, "MODEL_NAME", "another model")
    assert analysis.load_cache(folder) == {}


def test_a_photo_without_a_subject(folder, monkeypatch):
    monkeypatch.setattr(analysis.Subjects, "get", lambda: type("Nobody", (), {"main_subject": lambda self, img: None})())
    area, blur = analysis.focus_of(folder / "IMG_0.jpg")
    assert area == 0.0 and np.isnan(blur)


def test_a_photo_that_cannot_be_measured_is_not_flagged(folder):
    assert np.isnan(analysis.softness_of(folder / "damaged.jpg"))


def test_the_slow_checks_in_several_processes(monkeypatch):
    """With more than one worker the checks run in a pool of processes, results in order."""
    monkeypatch.setattr(analysis, "SLOW_WORKERS", 2)
    monkeypatch.setattr(analysis, "start_worker", int)  # instead of loading torch in each process
    with analysis.SlowChecks() as checks:
        assert checks.pool is not None
        assert list(checks.map(abs, [-3, 1, -2, 5])) == [3, 1, 2, 5]

# ---------- Unusual photos and folders (found by branch coverage) ----------

def test_a_large_photo_that_is_not_a_jpeg_is_halved_for_the_softness(tmp_path):
    pixels = np.random.default_rng(0).integers(0, 255, (400, 3000, 3), dtype=np.uint8)
    Image.fromarray(pixels).save(tmp_path / "pano.png")             # PNG: no fast half-size reading
    Image.fromarray(pixels).save(tmp_path / "pano.jpg", quality=95)
    softness = analysis.softness_metric(tmp_path / "pano.png")
    assert np.isfinite(softness) and abs(softness - analysis.softness_metric(tmp_path / "pano.jpg")) < 0.1


def test_a_photo_smaller_than_one_tile_is_not_measured(tmp_path):
    save_photo(tmp_path / "tiny.jpg", seed=0, size=(200, 100))       # half size: 100 x 50 pixels
    assert np.isnan(analysis.softness_metric(tmp_path / "tiny.jpg"))


def test_a_subject_too_small_to_measure(tmp_path):
    save_photo(tmp_path / "far.jpg", seed=0)
    img, _, _ = analysis.load_image(tmp_path / "far.jpg")
    mask = np.zeros((img.height, img.width), dtype=bool)
    mask[:10, :10] = True                                           # a distant bird
    area, blur = analysis.focus_metrics(img, mask)
    assert area == pytest.approx(100 / mask.size) and np.isnan(blur)


@pytest.fixture
def clean_folder(tmp_path):
    """2 photos, nothing else."""
    for i in range(2):
        save_photo(tmp_path / f"IMG_{i}.jpg", seed=i)
    return tmp_path


def test_a_deleted_thumbnail_is_made_again_without_the_model(clean_folder, clip, monkeypatch):
    library, _ = analyse(clean_folder)
    library.thumb_path(0).unlink()
    monkeypatch.setattr(analysis.Clip, "get", no_model)
    monkeypatch.setattr(analysis.Subjects, "get", no_model)
    again, _ = analyse(clean_folder)
    assert again.thumb_path(0).exists()
    assert np.allclose(again.embedding, library.embedding)


def test_many_new_photos_load_the_model_once(tmp_path, clip):
    for i in range(analysis.BATCH_SIZE + 2):                         # more than one batch
        save_photo(tmp_path / f"IMG_{i:02d}.jpg", seed=i, size=(300, 200))
    library, messages = analyse(tmp_path)
    assert len(library) == analysis.BATCH_SIZE + 2 and clip.embedded == len(library)
    assert messages.count("Loading the image model...") == 1 and messages.count("Reading photos") == 2


def test_the_next_photos_are_read_while_the_model_looks_at_these(tmp_path, clip, monkeypatch):
    """While the image model works on the first batch, threads already read the second: its
    thumbnails appear before the model is done (without the threads they never would)."""
    for i in range(analysis.BATCH_SIZE + 2):
        save_photo(tmp_path / f"IMG_{i:02d}.jpg", seed=i, size=(300, 200))
    second_batch = [analysis.cache_key(tmp_path, tmp_path / f"IMG_{i:02d}.jpg")
                    for i in range(analysis.BATCH_SIZE, analysis.BATCH_SIZE + 2)]
    embed, seen = clip.embed_images, []

    def slow_model(images):
        if not seen:  # the first batch: wait until the second one has been read meanwhile
            deadline = time.time() + 10
            while not all(analysis.thumb_path(tmp_path, k).exists() for k in second_batch):
                assert time.time() < deadline, "the next photos were not read while the model worked"
                time.sleep(0.01)
        seen.append(len(images))
        return embed(images)
    monkeypatch.setattr(clip, "embed_images", slow_model)
    library, _ = analyse(tmp_path)
    assert seen == [analysis.BATCH_SIZE, 2] and len(library) == analysis.BATCH_SIZE + 2


def test_only_the_slow_checks_are_left(clean_folder, clip, monkeypatch):
    """Everything else is cached, so the cache is not saved before the slow checks start."""
    analyse(clean_folder)
    cached = analysis.load_cache(clean_folder)
    for values in cached.values():
        del values["subject_area"], values["subject_blur"]
    analysis.save_cache(clean_folder, cached)
    saved = []
    original = analysis.save_cache
    monkeypatch.setattr(analysis, "save_cache", lambda folder, data: saved.append(1) or original(folder, data))
    library, messages = analyse(clean_folder)
    assert messages[:2] == ["Looking for photos...", "Loading the subject detector..."]
    assert len(saved) == 1 and np.allclose(library.subject_area, 0.25)  # saved once, after the focus check


# ---------- Damaged files, and saving the cache safely (found by the efficiency test) ----------

def test_a_damaged_file_that_is_replaced_is_read_again(folder, clip):
    analyse(folder)
    save_photo(folder / "damaged.jpg", seed=9)  # copied again from the memory card, now fine
    library, messages = analyse(folder)
    assert "damaged.jpg" in library.files and library.broken == [] and clip.embedded == 4
    assert analysis.load_damaged(folder) == set()


def test_a_deleted_damaged_file_is_forgotten(folder, clip):
    analyse(folder)
    assert len(analysis.load_damaged(folder)) == 1
    (folder / "damaged.jpg").unlink()
    library, _ = analyse(folder)
    assert library.broken == [] and analysis.load_damaged(folder) == set()


def test_a_damaged_list_that_cannot_be_read_means_trying_again(folder, clip):
    analyse(folder)
    analysis.damaged_file(folder).write_text("not json")
    library, messages = analyse(folder)
    assert "Reading photos" in messages and library.broken == ["damaged.jpg"]


def test_closing_the_app_while_the_cache_is_saved_keeps_the_old_cache(folder, clip, monkeypatch):
    first, _ = analyse(folder)
    cache = folder / analysis.STUDIO_DIR / "analysis.npz"
    before = cache.read_bytes()

    def cut_off(file, **arrays):  # the app stops halfway through writing
        file.write(b"half a file")
        raise KeyboardInterrupt
    monkeypatch.setattr(analysis.np, "savez", cut_off)
    with pytest.raises(KeyboardInterrupt):
        analysis.save_cache(folder, analysis.load_cache(folder))
    assert cache.read_bytes() == before
    assert len(analysis.load_cache(folder)) == 3
    assert not list((folder / analysis.STUDIO_DIR).glob("*.tmp.npz"))  # the half file is removed


def test_saving_leaves_no_temporary_file(folder, clip):
    analyse(folder)
    assert sorted(p.name for p in (folder / analysis.STUDIO_DIR).iterdir()) == \
        ["analysis.npz", "damaged.json", "thumbs"]


# ---------- Found by the code review ----------

def test_a_photo_that_cannot_be_read_just_now_is_tried_again_next_time(folder, clip, monkeypatch):
    """E.g. a OneDrive photo that is not downloaded, or a file locked by another program: it is
    left out this time, but not remembered as damaged."""
    real_load = analysis.load_image

    def locked(path, *args, **kwargs):
        if path.name == "IMG_1.jpg":
            raise PermissionError("in use by another program")
        return real_load(path, *args, **kwargs)
    monkeypatch.setattr(analysis, "load_image", locked)
    monkeypatch.setattr(analysis, "readable", lambda path: path.name != "IMG_1.jpg")
    library, _ = analyse(folder)
    assert library.files == ["IMG_0.jpg", "IMG_2.jpg"] and sorted(library.broken) == ["IMG_1.jpg", "damaged.jpg"]
    assert [k.split("|")[0] for k in analysis.load_damaged(folder)] == ["damaged.jpg"]
    monkeypatch.setattr(analysis, "load_image", real_load)  # available again
    library, _ = analyse(folder)
    assert library.files == ["IMG_0.jpg", "IMG_1.jpg", "IMG_2.jpg"] and library.broken == ["damaged.jpg"]


def test_running_out_of_memory_is_not_a_damaged_photo(folder, clip, monkeypatch):
    real_load = analysis.load_image
    monkeypatch.setattr(analysis, "load_image", lambda path, *a, **k:
                        (_ for _ in ()).throw(MemoryError()) if path.name == "IMG_0.jpg" else real_load(path, *a, **k))
    library, _ = analyse(folder)
    assert "IMG_0.jpg" in library.broken and "IMG_0.jpg" not in str(analysis.load_damaged(folder))


def test_a_damaged_file_really_is_read_to_the_end_before_it_is_called_damaged(tmp_path):
    (tmp_path / "x.jpg").write_bytes(b"not a photo" * 1000)
    assert analysis.readable(tmp_path / "x.jpg") and not analysis.readable(tmp_path / "missing.jpg")


def test_an_analysed_photo_that_cannot_be_read_any_more_is_left_out(clean_folder, clip, monkeypatch):
    """Its thumbnail was deleted and the file can no longer be read: no card without a picture."""
    library, _ = analyse(clean_folder)
    library.thumb_path(0).unlink()
    (clean_folder / "IMG_0.jpg").write_bytes(b"damaged now")  # (a new size: a new cache key, so read again)
    again, _ = analyse(clean_folder)
    assert again.files == ["IMG_1.jpg"] and again.broken == ["IMG_0.jpg"]


@pytest.mark.parametrize("content", ["null", "5", '{"a": 1}', '[1, "x"]'])
def test_a_strange_damaged_list_does_not_stop_the_folder_from_opening(folder, clip, content):
    analyse(folder)
    analysis.damaged_file(folder).write_text(content)
    library, _ = analyse(folder)
    assert library.broken == ["damaged.jpg"]


@pytest.mark.parametrize("content", [b"", b"PK cut off", b"not a zip file"])
def test_a_damaged_cache_means_analysing_again_not_a_folder_that_cannot_open(folder, clip, content):
    """E.g. a power cut while the cache was saved."""
    analyse(folder)
    (folder / analysis.STUDIO_DIR / "analysis.npz").write_bytes(content)
    library, _ = analyse(folder)
    assert len(library) == 3 and clip.embedded == 6  # read again


def test_two_analyses_of_one_folder_can_save_at_the_same_time(folder, clip):
    """The folder can be opened again while it is still analysed: each save has its own temporary file."""
    import threading
    analyse(folder)
    cached, errors = analysis.load_cache(folder), []

    def save_many():
        try:
            for _ in range(20):
                analysis.save_cache(folder, cached)
        except Exception as err:  # noqa: BLE001
            errors.append(err)
    threads = [threading.Thread(target=save_many) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == [] and len(analysis.load_cache(folder)) == 3
    assert not list((folder / analysis.STUDIO_DIR).glob("*.tmp.npz"))

