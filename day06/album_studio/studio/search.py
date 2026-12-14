"""Searching the photos by a description in your own words ("elephant drinking", "sunset",
"people in a car").

The photos' CLIP embeddings are already stored by analysis.py, and CLIP puts a photo and a text
that describes it close together. So a search embeds the words once (cached in
text_embeddings.npz with the subject descriptions, so searching the same words again is instant)
and compares them with every photo: one multiplication for the whole folder.

Which photos match: the ones that fit the words almost as well as the best photo does (within
BAND). Tried on the 2,046 trip photos, this keeps all 8 sunsets for "sunset" (the next photo is
far behind), all the lion cubs for "baby animal" and about 250 photos for "zebra", while a fixed
similarity limit could not: real matches score 0.17 for one search and 0.27 for another.

Does anything fit at all? The closest photos are always found, even when nothing in the folder
shows the words: "sunset" in a safari folder without sunsets found living rooms in warm evening
light. So the best matches are compared with a caption that says nothing ("a photo"): a photo
that really shows the words fits them clearly better than that (by CLEAR_LIFT), one that is only
the closest does not. On 27 searches with a known answer this kept every real match (the weakest,
"a building", 0.059 better) and caught the clear misses (sunset in the safari folder -0.012,
birthday cake, city street, beach, snow). It is not perfect: "giraffe" in a trip without giraffes
still looks like a match (0.131), probably because other long-necked animals are close.
"""
import logging

import numpy as np

from . import subjects
from .analysis import Clip

log = logging.getLogger(__name__)  # debug lines: shown by the tests when a test fails

MAX_LENGTH = 80
BAND = 0.03       # a photo matches when its similarity is at most this much below the best photo's
WIDE_BAND = 0.06  # "Show more": also photos that fit a little less
MAX_RECENT = 6    # recent searches kept per folder
EXAMPLES = ["sunset", "baby animals", "people in a car", "a bird flying"]  # shown before the first search
OWN_PROMPT = ("a photo", "a picture", "an image")
NEUTRAL = ["a photo", "a picture of something", "an image"]  # captions that say nothing about a photo
CLEAR_LIFT = 0.05  # how much better than NEUTRAL a photo must fit the words to really show them
CLEAR_AMONG = 10   # ... one of this many best matches


def clean(text):
    """The words as searched: spaces tidied, at most MAX_LENGTH characters."""
    return " ".join(str(text or "").split())[:MAX_LENGTH].strip()


def is_english(text):
    """The image model learned English words; Hebrew (or other alphabets) finds nothing useful."""
    return not any(c.isalpha() and not c.isascii() for c in text)


def prompt(query):
    """The text given to the image model: CLIP learned from photo captions, so "sunset" becomes
    "a photo of sunset" (it fits photos a little better), unless the words already say so."""
    return query if query.lower().startswith(OWN_PROMPT) else f"a photo of {query}"


def needs_model(query):
    """True when these words were never searched before (the model must embed them)."""
    return bool(subjects.text.missing([prompt(query)] + NEUTRAL))


def model_loaded():
    return Clip._instance is not None


def embed(query):
    """Embed the words with the image model and cache them (slow only while the model loads)."""
    subjects.text.compute([prompt(query)] + NEUTRAL)


def clearly_shown(embeddings, ids, similarity):
    """True when one of the best matches among ids fits the words clearly better than a caption
    that says nothing (see the top of this file); False when they are only the closest photos."""
    if not ids:
        return False
    best = sorted(ids, key=lambda i: -similarity[i])[:CLEAR_AMONG]
    neutral = np.array([subjects.text.describe([p]) for p in NEUTRAL])
    lift = similarity[best] - (embeddings[best] @ neutral.T).max(axis=1)
    log.debug("search: the best matches fit the words %.3f better than %r (clearly from %s)", lift.max(),
              NEUTRAL[0], CLEAR_LIFT)
    return bool(lift.max() >= CLEAR_LIFT)


def scores(embeddings, query):
    """How well each photo fits the words (cosine similarity of the embeddings)."""
    return embeddings @ subjects.text.describe([prompt(query)])


def matches(similarity, ids, wide=False):
    """The photos among ids that match: within BAND (WIDE_BAND for "Show more") of the best of
    them, best first."""
    if not ids:
        return []
    best = max(similarity[i] for i in ids)
    limit = best - (WIDE_BAND if wide else BAND)
    found = sorted((i for i in ids if similarity[i] >= limit), key=lambda i: -similarity[i])
    if log.isEnabledFor(logging.DEBUG):
        log.debug("search: best similarity %.3f, photos from %.3f match: %s of %d photos (%s)", best, limit,
                  len(found), len(ids), ", ".join(f"{i}: {similarity[i]:.3f}" for i in found[:12])
                  + (" …" if len(found) > 12 else ""))
    return found


def remember(searches, query):
    """The list of recent searches with this one first (each once, at most MAX_RECENT)."""
    return ([query] + [s for s in searches if s.lower() != query.lower()])[:MAX_RECENT]
