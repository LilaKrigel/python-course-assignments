# Day 06 Assignment: Search the Photos in Your Own Words

## The assignment

> Copy your solution from day05 and extend it with some feature. It is up to you what kind of a
> feature you'd like to add, but make it interesting.

And before that: review the Day 05 projects of two other students and open an issue on each.

## Reviewing two other students' projects

I picked two projects that are not about science, and whose repositories had fewer than 2 issues:

- **Meira's grocery planner**
  ([issue](https://github.com/mbarenh1/assignments/issues)): `pytest` alone finds no tests,
  because the test file isn't named `test_*.py`. Quantities ("milk x3") are not counted in the
  budget. "steak" is filed under beverages, because "tea" is inside the word. The Hebrew example
  in the empty box looks like items already on the list. Hebrew items get no budget (₪0, while
  the same list in English costs ₪43).
- **Ehud's investment calculator**
  ([issue](https://github.com/ehudelfer/Ehud_Maven_Assignments/issues)): all 18 tests pass and the
  results match my own calculations. Typing "1,000" or "5%" shows an error about the years
  field. I also suggested a feature: ready-made options (a bank deposit, the S&P 500) compared on
  one chart.

## What I did

I copied Album Studio, the photo album app from [Day 04](../day04/README.md) with its
[Day 05](../day05/README.md) tests, into [album_studio/](album_studio/). The Day 04 copy is
unchanged. The new feature: **search the photos by typing what you're looking for**, in your
own words: "sunset", "baby animals", "people in a car", "lions sleeping".

Before, step 2 (*Pick photos*) could only filter by the subjects the app recognises: an animal
species, *People*, *Views*, *Other*. A search finds what no list of subjects has: a moment
("lions sleeping"), a light ("sunset"), an age ("baby animal") or a place ("people in a car").
Photo apps like Google Photos and Apple Photos have this. Album Studio does it on your own
computer, without uploading the photos anywhere.

![The search for "baby animal": 7 groups of lion cubs, best match first](search_baby_animal.jpg)

### How to use it

- Type in the search box at the top of step 2 and press Enter (or **/** to jump to the box).
- The groups with matching photos are shown, **best match first**. Each card shows its best
  matching photo, and "3 of 12" says how many of the group's photos match.
- The subject chips count the results ("Animals 7"). Click one to keep only those, or switch
  to *Picked* to search the album so far. *Trip order* shows the results by day.
- Open a group to see its matching photos, best first (*show all 12* for the rest), and ♡ them
  as usual.
- *Show more* also shows photos that fit a little less. *Clear* goes back to all photos.
- Recent searches are kept per folder, one click away. Before the first search, examples are
  shown.
- The image model learned English. Hebrew words get a note saying so.

The first search after the app starts loads the image model (about 7 seconds, with a progress
page). Every later search takes 0.1–0.3 seconds for 2,046 photos.

**Run it:**
```
cd album_studio
pip install -r requirements.txt
python run.py
```
The libraries are in [album_studio/requirements.txt](album_studio/requirements.txt) (Flask,
NumPy, Pillow, open_clip and torchvision). The search needs no new library.

### How it works

When a folder is opened, Album Studio already saves a **CLIP embedding** of every photo: a list
of 768 numbers that describes what the photo shows. CLIP turns a text into the same kind of
list, and a photo and a text that describes it end up close together. The app already used this
to recognise the subjects.

A search:
1. turns the words into a caption, "a photo of sunset" (CLIP learned from photo captions),
2. embeds it with CLIP (cached in `text_embeddings.npz`, so the same words are instant next time),
3. compares it with every photo: one matrix multiplication for the whole folder,
4. keeps the photos that fit **almost as well as the best photo** (at most 0.03 below it), and
   shows their groups best match first.

The code is in [studio/search.py](album_studio/studio/search.py) (the business logic) and
[studio/steps/pick_photos.py](album_studio/studio/steps/pick_photos.py) (the search in step 2:
`search()`, `listing()`, `cover()`, the group page).

### Choosing which photos match

The hard part was deciding where the results stop. I tried six rules on my 2,046 trip photos,
with 20–30 searches each, and looked at contact sheets of the top 60 photos with their scores:

| Rule | What happened |
|---|---|
| A fixed similarity limit | Doesn't work: real matches scored 0.17 for "sunset" and 0.27 for "zebra". |
| Photos far above the folder's average (z-score) | Works for rare things (sunsets), but not for common ones: "lion" is in 761 photos, so a lion photo is not unusual. |
| The words must fit better than general descriptions ("a landscape photo"…) | "Sunset" found nothing: a sunset is also a landscape. |
| The words as one more class next to the app's subjects | "People smiling" found nothing, though the smiling photo was the closest. |
| **Within 0.03 of the best photo** (chosen) | All 8 sunsets and nothing else (the 9th photo is far behind). All the lion cubs for "baby animal", the people in the safari car, ~250 photos for "zebra". |

The chosen rule has one weakness: when the trip has nothing that fits (there are no giraffes),
it still shows the closest photos (empty savanna). The page says so under the results: "If
nothing in your photos fits, these are the closest ones."

### Tests

The search has 27 new fast tests, and a new kind of photo in the dataset. With the Day 05 tests,
that makes 126 fast tests, taking about 5 seconds:

```
cd album_studio
pip install -r requirements-dev.txt
python -m pytest tests                 # the fast tests
python -m pytest tests --dataset       # also the photo dataset, with the real image model
```

**The business logic** (18 tests,
[tests/test_search.py](album_studio/tests/test_search.py)):

- **The words:** tidying, the caption for the image model, noticing words that aren't English,
  recent searches (newest first, each once, at most 6).
- **Which photos match:** within 0.03 of the best (0.06 with *Show more*), best first.
- **In step 2:** only groups with matching photos; a group found by 2 of its 12 photos ("2 of 12
  photos match"); best match first; chips count the results; searching inside a subject or the
  picked photos; hidden photos are not found; an opened group shows its matching photos; recent
  searches are saved; the page address keeps the search.
- **New words:** embedded at once when the model is loaded, otherwise while the progress page is
  shown.

The Day 05 fake image model learned search words. In the tests, "a photo of zebra" points the
same way as the photos that show a zebra, so every expected result is easy to see. The tests
need no photos and no model.

**The web pages** (9 tests, [tests/test_search_pages.py](album_studio/tests/test_search_pages.py)):
the pages are requested through Flask's test client, as a browser would, without starting a
server:

- the search box, with examples before the first search and recent searches after
- the result line ("1 group match “zebra”, best first."), the cards and "2 of 12", *Best match*
  as the order, *Clear*, *Show more* and *Show only the best*
- the words are shown safely (`<b>lion</b>` is shown as text, not as HTML)
- the note for words that aren't English
- "Nothing of Lion matches “people”" with a link to search all subjects
- an opened group with its matching photos, and *show all*
- the first search shows the progress page while the model loads, then the results

**The photo dataset, with the real image model** (`tests/test_dataset.py`): a new folder
`search/<words>/`, in the Day 05 style where the folder name is the answer. Every photo in
`search/sunset/` must be found by a search for "sunset", among all the photos the app shows. The
fake dataset gets a drawn sunset for it. My dataset also has 8 trip photos: two each for
"sunset", "baby animal", "hippo in the water" and "lions sleeping". To add your own, copy photos
into `search/<your words>/`.

**Also checked in the real app** on the 2,046 trip photos (the folder's own `project.json` was
copied, so my choices were not changed): 7 searches, *Show more*, trip order, Hebrew words, a
search inside a subject, opening a group, recent searches, and steps 1 and 3 still open.
Screenshots in Edge at desktop and phone width.

## Then: opening a new folder 3.5× faster

When I opened another folder of 1,146 photos, the first analysis said "about 74 minutes left"
at the focus check. That step finds the main animal or person in every photo (a Mask R-CNN
detector) and measures whether it is sharp. Timing each part on 8 photos showed that the
detector took 5 seconds per photo, and everything else together about 1.5 seconds.

I first suggested a lower resolution. Measured, it barely helped: the photos were already shrunk
to 512–768 pixels for the detector, and going down to 320 saved only 20%. The time went into the
detector's later stages: it considered 1,000 candidate regions and outlined up to 100 objects,
while the app only needs the largest animal or person. Two changes, in
[studio/analysis.py](album_studio/studio/analysis.py):

| Change | Focus check per photo | Results |
|---|---|---|
| Before | 2.8 s | |
| 300 candidate regions instead of 1,000, at most 10 objects | 1.55 s | the same subjects, blur within 0.01 |
| A lower resolution as well (384 pixels) | 1.09 s | one small subject missed, so not used |
| Fewer regions, in **4 processes side by side** | **0.8 s** | the same |

Running several processes helps because the detector uses many cores poorly: 16 threads were
only 20% faster than 6. The detailed sharpness check, which follows, runs in the same processes:
0.18 instead of about 1.1 seconds per photo.

Checked on 80 trip photos analysed from scratch: every photo got the same verdict as before
(blurry, dark, out of focus, soft or fine), and the 126 fast tests still pass.

## What I learned

- An embedding that was computed for one feature (recognising subjects) can be used for another
  (search) for almost free: no new model, no new analysis of the photos.
- Comparing a text with 2,000 photos is a single matrix multiplication, fast enough to run on
  every page view.
- Ranking is easy, deciding where the results stop is hard. A rule relative to the best result
  worked better than any absolute limit, because similarity values differ a lot from one search
  to the next.
- Trying rules on real data (contact sheets with scores) showed problems that reasoning alone
  missed: "sunset" fails a rule that sounds right.
- Measure before optimising: the obvious fix (a lower resolution) was not where the time went.
  Timing each part found a fix that was faster and kept the results the same.
- Putting the search in the page address (`/step/pick?q=sunset`) made Back, reload, sharing a
  link and the group pages work without extra code.

## AI Prompts Used

**Prompt 1:**
> My question is what feature can we add? What is usually in those kind of apps that we are
> missing?

Claude listed 8 features that photo apps usually have (search by text, automatic album, photo
book layout, trip summary, captions, editing, people recognition, slideshow), with how
interesting and how much work each is. Before suggesting a map of the trip, it checked my photos:
the camera writes no GPS position, so that one was left out. It recommended search by text.

**Prompt 2:**
> Add search by text.

Claude tried six rules for which photos match on my photos (see the table above) before
choosing one, then built the search, the tests and this README.

**Prompt 3:**
> Add test for the new feature.

There were 18 tests of the search logic already. Claude added tests of the web pages (Flask test
client) and a `search/<words>/` folder in the photo dataset, checked with the real image model.

**Prompt 4** (with a screenshot of the progress page: "Checking focus (519 of 1146), about 74
minutes left"):
> I think we might have a bug, it is taking hours to upload this stage.

It was not a bug: a new folder is analysed once, and the focus check was the slow part.

**Prompt 5:**
> Find me a better way to improve this, I want a fast solution. Maybe we can use a lower
> resolution for this focus problem?

Claude timed each part first. A lower resolution saved little and missed a subject, so it used
fewer candidate regions and 4 processes instead (the table above).
