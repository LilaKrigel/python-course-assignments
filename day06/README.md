# Day 06 Assignment: Search the Photos in Your Own Words

## The assignment

> Copy your solution from day05 and extend it with some feature. It is up to you what kind of a
> feature you'd like to add, but make it interesting.

And before that: review the Day 05 projects of two other students and open an issue on each.

## Reviewing two other students' projects

I picked two projects that are not about science, and whose repositories had fewer than 2 issues:

- **Meira's grocery planner**
  ([issue](https://github.com/mbarenh1/assignments/issues/1)): `pytest` alone finds no tests,
  because the test file isn't named `test_*.py`. Quantities ("milk x3") are not counted in the
  budget. "steak" is filed under beverages, because "tea" is inside the word. The Hebrew example
  in the empty box looks like items already on the list. Hebrew items get no budget (₪0, while
  the same list in English costs ₪43).
- **Ehud's investment calculator**
  ([issue](https://github.com/ehudelfer/Ehud_Maven_Assignments/issues/1)): all 18 tests pass and the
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
it still finds the closest photos (empty savanna). Since prompt 19 the app checks whether any
photo *clearly* shows the words (better than a caption that says nothing, "a photo"); if none
does, the page says "No photo clearly shows “sunset”: your photos probably have none", with a
link to show the closest photos anyway.

### Tests

The search has 27 new fast tests, and a new kind of photo in the dataset. With the Day 05 tests,
that made 126 fast tests (257 after [the tests for the gaps](#then-tests-for-the-gaps-73--98) and
[the efficiency test](#then-an-efficiency-test-pages-10-to-45-faster)), taking about 11 seconds:

```
cd album_studio
pip install -r requirements-dev.txt
python -m pytest tests                 # the fast tests
python -m pytest tests --dataset       # also the photo dataset, with the real image model
python -m pytest tests --cov=studio --cov-branch --cov-report=html:../coverage_report   # coverage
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
- the result line ("1 group closest to “zebra”, best first."), the cards and "2 of 12", *Best match*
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

**Later: the first stage, "Reading photos", in parallel.** A new folder of 853 photos still showed
"about 12 minutes left" while the photos were read. Timing each part on a quiet computer: the
image model (CLIP) takes 400 ms per photo, and opening the photo, measuring its sharpness and
saving its thumbnail about 200 ms more, one photo after the other. Now **4 threads read the next
16 photos while the model looks at the current 16**, so reading costs no extra time. On 128 of my
photos, model loading included: 79 → 63 seconds (1.26×), with exactly the same results.

| Tried | Result | Used? |
|---|---|---|
| Reading the next photos in threads while the model works | 555 → 430 ms per photo | yes |
| The model in several processes, as for the focus check | at most 8% faster, 1.7 GB per process | no |
| More threads for the model (16 → 22) | about 4% | no |
| The model in 8-bit numbers (int8) | 1.8× faster, but an elephant became "other animals" | no |

Several processes first looked 2.3–2.8× faster, but that was measured while the app was busy
analysing a folder: 22 threads fighting for the cores waited for each other. Measured again on a
quiet computer, the model already uses the cores well (unlike the subject detector). A test
checks that the next photos are read while the model works; it fails with the old code.

## Then: tests for the gaps (73% → 98%)

A coverage report (`pytest-cov`) showed which lines of the app the tests run: 73%. The logic
that decides things was well tested (search 94%, picking 93%), but the web pages of steps 1 and
3, opening a folder and the analysis of a folder were not: `server.py` 48%, `analyse()` never.
49 new tests:

- **The web pages** (41 tests, [tests/test_pages.py](album_studio/tests/test_pages.py)), through
  Flask's test client: the welcome page, opening a folder (also one that doesn't exist, one that
  can't be analysed, and the folder window, faked), the progress page, closing; every page and
  button of step 1 (groups by day, stacks, the review page, hiding and keeping photos, the
  switch, merging and moving photos, a warning for very large groups) and step 3 (the album in
  order, the page to print, saving it and opening its folder); the thumbnails and large photos;
  a button never sends the browser to another website afterwards.
- **Analysing a folder** (8 tests,
  [tests/test_analyse_folder.py](album_studio/tests/test_analyse_folder.py)): tiny real image
  files, with a fake image model and subject detector. Every photo is read and checked, a
  damaged file is listed; the second time everything comes from the cache; only a new photo is
  read; the slow checks continue where they stopped; the checks run in several processes.

| File | Before | After |
|---|---|---|
| `server.py` (the web pages) | 48% | 97% |
| `analysis.py` (reading the photos) | 58% | 90% |
| `steps/group_similar.py` (step 1) | 67% | 100% |
| `steps/export.py` (step 3) | 69% | 97% |
| `project.py` | 91% | 100% |
| **All** | **73%** | **94%** |

To check that the new tests can fail, three bugs were put into the app on purpose, one at a
time: going back to any website after a button, the sharpness check running again for every
photo, kept photos staying hidden. Each one made a new test fail.

**Branch coverage.** Line coverage counts a line as tested once it ran; branch coverage also
asks whether every `if` went both ways. (Python's coverage tool has no *condition* coverage, which
would check each part of `a or b` on its own; branch coverage is the closest.) It found 38 places
that went only one way: the *By subject* and *Best first* orders of step 2, the Undo button,
error cases (a group that no longer exists, saving while a save is running), unusual photos (a
large PNG, a photo smaller than one measuring tile, a deleted thumbnail, more than 16 new photos).
39 more tests, and now every `if` of the app goes both ways:

| | Lines | Branches taken both ways |
|---|---|---|
| Before the tests for the gaps | 73% | not measured |
| After the first 49 tests | 94% | 93% (38 one way) |
| After 39 more | **98%** | **100%** |

Only loading the real models (CLIP and the detector) is never run by the fast tests; the photo
dataset checks it with `--dataset`.

**A bug it found.** The first test of *Best first* failed: the sharpest photo of the trip was not
first. The quality score is 70% sharpness and 30% resolution, each turned into a rank from 0 to 1.
But `rank01()` gave equal values different ranks, by their place in the list, and all 2,046 trip
photos come from one camera, so they have the same resolution. The "resolution" part was really
*how late in the trip the photo was taken*: the last photos got up to 0.3 extra. Now equal values
get the same rank
([studio/analysis.py](album_studio/studio/analysis.py), `rank01`), with two tests that fail with
the old code. It mostly changes the *Best first* order; the best photo of a burst could change
only when two photos were almost equally sharp.

## Then: an efficiency test (pages 10 to 45× faster)

A script timed every page and button of the app on the real 2,046 trip photos, through Flask's
test client, five times each (with a copy of `project.json`, so my choices were not changed).
Every page took under a quarter of a second, but the pages of steps 2 and 3 took about 200 ms
even when they sent only 3 KB, so the time went into working things out, not into the page.
Python's profiler (`cProfile`) showed where:

- **About 60%: recognising the subjects**, twice for every page and button. The species
  probabilities were worked out group by group, 677 small multiplications, although each photo's
  row does not depend on its group. Now: one multiplication for all photos
  ([studio/subjects.py](album_studio/studio/subjects.py)). And step 2 remembers the subjects of
  the last 8 groupings ([studio/steps/pick_photos.py](album_studio/studio/steps/pick_photos.py)):
  they only change when step 1 changes the groups or hides a photo.
- **About 25%: finding the bad photos**, 5 times for every page: every photo's 9 rules, about
  10,000 checks per page. The values never change, so now they are checked once per folder
  (`Library.with_problems` in [studio/analysis.py](album_studio/studio/analysis.py)).

| | Before | After |
|---|---|---|
| Step 1 main page | 53 ms | 19 ms |
| Step 2 main page (all orders) | 240 ms | 26 ms |
| Step 2: picked only, hidden, one group | 160–245 ms | 5–8 ms |
| A search (words searched before) | 170–225 ms | 6 ms |
| Step 3 pages | 200 ms | 4 ms |
| Picking a photo (the button, then the page again) | about 400 ms | about 40 ms |

A second script compared the new code with the old one on the trip: the same 107 hidden photos,
the same 280 cards with the same subjects, the same step 2 page. (This README first said the
photo dataset tests passed here too. They had not run: `--dataset tests/test_dataset.py` takes the
test file as the dataset folder, so only the fast tests ran. Found and run properly in prompt 18.)

**Two problems the test found on the way:**

- **A damaged photo was read again every time the folder opened**, and because of it the whole
  analysis cache (3.7 MB) was written again, unchanged. My 1,148-photo folder has two damaged
  files. Now they are remembered in `.album_studio/damaged.json`, and the cache is only written
  when something new was measured. A damaged file that is replaced (copied again from the card)
  has a new size and date, so it is read again.
- **The analysis cache was written straight over the old file**, so closing the app while saving
  could lose an analysis that takes over an hour. Now it is written to a temporary file first, which
  then replaces the old one, as `project.json` already was.

The first search with new words took 13.6 s in the test, not the 7 seconds written above. Measured
alone, loading the model takes 7 seconds (0.6 of them checking online for a newer model), so it
was the computer being busy at the time, and nothing was changed. 10 new tests: the subjects are
worked out once and again when the groups change, the bad photos are found once, a damaged file is
not read again but is when it is replaced or deleted, and closing the app while saving keeps the
old cache. Every `if` of the app still went both ways.

## Then: the analysis on the graphics chip (2.2–2.8× faster)

The laptop (Intel Core Ultra 7 155H) has Intel Arc graphics, and Intel's OpenVINO runs PyTorch
models on it. Measured first, each model on its own:

| | Processor (PyTorch) | Graphics chip (OpenVINO) | Results |
|---|---|---|---|
| Image model (CLIP), "Reading photos" | 649 ms per photo | **76 ms (8.5×)** | same subjects, 64 of 64 photos |
| Subject detector, "Checking focus" | 661 ms per photo | **296 ms (2.2×)** | same subject, 32 of 32 photos |
| OpenVINO on the processor only | | 1.8× for the image model | |
| The AI chip (NPU) | | could not compile the image model | |

The detector (Mask R-CNN) cannot move completely: how many regions it outlines differs from
photo to photo. Its first stages (the backbone that turns the photo into features, and the head
that proposes regions) are fixed-size and do most of the work; they run on the graphics chip,
converted once with any photo shape and compiled for each shape (landscape, portrait, ...) in 2-4
seconds. Choosing among the regions and outlining the subject stay in PyTorch.
[studio/accelerate.py](album_studio/studio/accelerate.py) converts and saves the models once in
`model_cache/`; OpenVINO keeps the compiled versions there, so later starts take seconds. Without
OpenVINO or an Intel graphics chip (or with `ALBUM_STUDIO_DEVICE=cpu`), everything runs on the
processor as before, and if the graphics chip fails during an analysis the app goes on there.

The whole analysis of 96 trip photos, model loading included:

| Stage | Processor | Graphics chip |
|---|---|---|
| Reading photos | 31.8 s | **7.8 s** |
| Checking focus | 54.8 s | **18.8–20.9 s** |
| Checking sharpness in detail | 11.2 s | 9.9 s |
| Everything | 119 s | **55–59 s** |

Every photo got the same verdict (96 of 96: blurry, dark, out of focus or fine), the same subject
was found in all, and the subject blur differs by at most 0.003 (the graphics chip computes with
16-bit numbers). For a big library: about 0.4 instead of 1 second per photo, so 2,000 photos in
about 14 minutes instead of 34. The photo dataset (39 tests, analysed again from scratch on the
graphics chip) passes.

Also faster: the detailed sharpness check spent 2/3 of its time averaging 9 neighbouring pixels.
Adding up 9 shifted views of the photo instead of a running sum is 2.1× faster with exactly the
same numbers (the pixels are whole numbers, so the sums are exact).

Tried and not used: more processes for the focus and sharpness checks (6 instead of 4: 15% faster
for more memory; 8: slower), doing both checks together for each photo (no difference).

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
- A test written only to make a branch go the other way found a real bug: aiming at coverage
  made me write a test nobody had thought of.
- Coverage shows what the tests never run, not whether they check the right thing: the lines
  of the web pages were run by no test at all, but a bug put in on purpose is what proves a test
  can catch it.
- A page that sends 3 KB but takes 200 ms is working something out again and again. A profiler
  showed it in one run: the same answer computed twice per page, and a check of 2,046 photos five
  times per page. Computing it once was 10 to 45 times faster, with the same results.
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

**Prompt 6:**
> Commit and push day06. Why do we have branches? I think it can be our main branch. Yes, delete
> the day04 branch.

Claude explained that a branch is a separate line of commits, used to try something before it
goes into `main`. `main` had nothing that `day04` didn't, so `main` was moved forward to it
without changing any history, and the `day04` branch was deleted.

**Prompt 7:**
> Run a test coverage. Create an HTML report. Create me a skill for running a coverage test and
> the HTML report; I want to be able to use this skill in other projects as well.

Claude ran the tests with `pytest-cov` (73%), wrote the HTML report, and made a Claude Code
skill in my user settings, so `/coverage` works in any Python project: it finds how the tests run,
writes the report, and lists the functions with the most untested lines.

**Prompt 8:**
> Add tests for the gaps.

Claude wrote 49 tests for the web pages and the analysis of a folder (73% → 94%), and put three
bugs into the app on purpose to check that the new tests catch them.

**Prompt 9:**
> Run a condition coverage. Add tests for them.

Claude explained that Python's coverage tool measures branch coverage (every `if` both ways), the
closest to condition coverage, and ran it: 93%, with 38 branches taken one way only. It added 39
tests, until every branch went both ways. One of them found the `rank01` bug above, which Claude
fixed and checked: the new tests fail with the old code and pass with the fix.

**Prompt 10:**
> Run an efficiency test.

Claude timed every page and button on my trip photos, without changing my files, and profiled
the slowest kind of page. It found where the time went (above), and that damaged photos made the
app rewrite its cache every time a folder opened.

**Prompt 11:**
> Yes, make it faster. Write code to deal with the problems you found better.

Claude made the changes above, checked that the results on my photos are the same as with the old
code, added 10 tests, and timed the pages again.

**Prompt 12** (with a screenshot: "Reading photos (48 of 853), about 12 minutes left"):
> It is still taking a long time. How can we improve this step specifically even more? Can we do
> things in parallel? Threads?

Claude timed each part of reading a photo, then tried four ideas (the table in "opening a new
folder" above). Threads that read ahead helped. Several processes looked like a big win until
it measured again on a quiet computer, so that code was removed again.


**Prompt 13** (the app's console output):
> RuntimeError: main thread is not in main loop
> "POST /pick-folder HTTP/1.1" 500 -
> Tcl_AsyncDelete: async handler deleted by the wrong thread

The *Choose folder* button opened the folder window with tkinter, which only works in a program's
main thread, while the web server answers every click in a new thread. So the button sometimes
failed, and could even end the app. Now the window runs as a small Python program of its own
(`ask_folder()` in [studio/server.py](album_studio/studio/server.py)); if it cannot be shown, the
page asks to type the folder's path. 3 tests, one of them with a real second process, asked from
several threads at once, with a Hebrew folder name.

**Prompt 14** (with a screenshot of the top bar):
> I think that clicking on the Album Studio logo should bring me back to the first page of
> selecting a folder.

The logo did link to the first page, but that page sends you on to step 1 while a folder is open.
Now the logo leads to `/folders`: the same page, with *Continue with 100CANON →* on top, so going
there closes nothing. 2 tests.

**Prompt 15** (with a screenshot: "Reading photos (64 of 1148), about 55 minutes left"):
> It does not seem faster to me. Check it.

Claude counted the new thumbnails while the app worked: 0.63 seconds per photo, so about 12
minutes for the stage, not 55. The estimate was wrong: it divided the time since the stage began
by the photos done, and that time included loading the image model, a minute or two right after
a restart. Now the time left is measured from the first finished batch, and shown only once there
is something to measure (also for the focus check, whose detector loads the same way). A test
with a fake clock fails with the old estimate (2.5 hours after 16 photos). 0.63 instead of the
0.43 seconds measured before: the laptop was on battery, where Windows slows the processor.

**Prompt 16:**
> Do a code review, check again how we can make this step even faster for big libraries, I want
> the best speed we can get.

The review (Claude Code's code-review skill) found 8 problems, all fixed, each with a test:
- A photo that could not be opened *just now* (a OneDrive photo not downloaded, a file locked
  by another program) was remembered as damaged forever. Now only a file that can be read but is
  not a photo counts as damaged; the others are tried again next time.
- Two analyses of the same folder (possible since the logo page) could save the cache at the
  same moment; on Windows the second failed with "Access is denied". Saves now take turns.
- Two step 2 pages at the same moment could break the remembered subjects (a lock now).
- A damaged `analysis.npz` (e.g. a power cut while saving) stopped the folder from opening; now
  the photos are analysed again. The cache is written to the disk before it replaces the old one.
- Also: a strange `damaged.json`, a photo listed both in the album and as damaged, the time left
  after a later model load, and `rank01`: equal values now share the average of their places, so
  one phone photo among 2,000 camera photos is not pushed to the end of the scale.

For speed, Claude measured Intel's OpenVINO, which runs the models on the laptop's Arc graphics:
the image model 8.5x faster (76 instead of 649 ms per photo, the same subjects for 64 of 64
photos), the subject detector 2.2x (its first stages on the graphics: 296 instead of 661 ms, the
same subjects for 32 of 32 photos). The laptop's AI chip (NPU) could not run the image model.

**Prompt 17** (with a screenshot: "sunset" finding a living room in warm evening light):
> The search is definitely not working good.

This folder has no sunsets: Claude scored all 1,146 photos, also the hidden ones, and the best 24
were all rooms, windows and plants (best score 0.170). The search showed the closest photos, as
designed, but the page said "5 groups match", which sounded like a promise. Claude tried two ways
to tell "nothing fits" automatically, on 23 searches with a known answer: how far the best photos
stand out from the rest of the folder, and whether the words beat the app's other descriptions.
Neither works: the striped window blinds stand out for "zebra" more than the real sleeping lions do
for "lions sleeping", and real sunsets lose to "a landscape photo". So the page now says "5 groups
closest to “sunset”", and: "The image model always finds the closest photos, even when none
really shows “sunset”: if these don't fit, your photos probably have none."

**Prompt 18:**
> Yes, install OpenVINO and build it.

Claude installed OpenVINO, wrote `studio/accelerate.py` and moved both models (see "the analysis
on the graphics chip" above), with a fallback to the processor. The first test run showed both
models still on the processor (a shape was passed inside an extra list); found because the timing
and the results were exactly the same as before. It also found that it had run the photo dataset
wrongly all along (`--dataset tests/test_dataset.py`), ran it properly (39 tests pass, analysed
afresh on the graphics chip) and corrected this README. 6 new tests: choosing the processor, no
OpenVINO, filling up the last batch, a model converted once and reused, a tiny model giving the
same results through OpenVINO, and falling back when the graphics chip fails.

**Prompt 19:**
> The search in the second step is not working so good, when I type "sunset" it finds strange things.

Claude first checked that the folder's analysis was right: the embeddings of 24 photos computed
again from the files were exactly the stored ones. A contact sheet of the whole folder showed the
answer to prompt 17 had been wrong too: `100CANON` is mostly the safari (zebras, elephants,
giraffes, buffalo), with some home photos, and no sunsets. A third idea finally worked: compare
the words with a caption that says nothing ("a photo", "an image"). A real sunset fits "a photo
of sunset" much better than "a photo"; a warm living room fits both the same. On 27 searches with
a known answer, the best matches of every real search fit at least 0.059 better, while "sunset"
in this folder fits 0.012 *worse*. So when no photo is at least 0.05 better, step 2 lists nothing
and says: "No photo clearly shows “sunset”: your photos probably have none", with *Show the
closest photos anyway*. In this folder: sunset, snow, a birthday cake and the beach now find
nothing; zebra, elephant, giraffe, a parrot, a cat, a dog, monkeys, a woman with a hat and lion
(a lion lying on a tree branch, many times) are found as before. 7 new tests, and the photo
dataset now also checks that each of its searches counts as clearly shown (it does).

