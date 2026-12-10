import re

from fastapi import APIRouter, HTTPException, Response
from backend.services.scripture_selection import bind, catalog, resolve, verify

from backend.core.bible_chapter_metadata import BIBLE_CHAPTER_VERSE_COUNT
from backend.models.query_decision import QueryDecision
from backend.models.query_models import QueryRequest
from backend.services.crisis_detector import detect_crisis  # Tier 0 import

router = APIRouter()

# Maximum number of clarification redirects allowed
MAX_REDIRECTS = 3

_COMPACT_REFERENCE = re.compile(
    r"(?P<book>(?:[1-3]\s*)?[^\W\d_]+(?:\s+[^\W\d_]+)*)"
    r"(?P<gap>\s*,?\s*)(?P<digits>[0-9]{3,})"
    r"(?:\s+through\s+(?P<end>[0-9]{1,3}))?[.!?,;]*",
    re.IGNORECASE,
)
_CANONICAL_BOOKS = {book.casefold(): book for book in BIBLE_CHAPTER_VERSE_COUNT}
_CLARIFY_REFERENCE = "Enter the chapter and verse with a colon, for example John 3:16."


def normalize_compact_reference(question: str) -> str | None:
    """Return a unique compact reference, the original question, or None to clarify."""
    match = _COMPACT_REFERENCE.fullmatch(question)
    if not match:
        return question

    digits = match["digits"].lstrip("0")
    end = int(match["end"]) if match["end"] is not None else None
    if end is None and (len(digits) < 3 or (len(digits) == 3 and int(digits) <= 150)):
        return question

    book_text = " ".join(match["book"].split())
    book = _CANONICAL_BOOKS.get(book_text.casefold())
    if book is None:
        # Preserve the old clarification for spaced, single-word book candidates.
        if end is None and match["gap"].isspace() and re.fullmatch(r"(?:[1-3]\s*)?[^\W\d_]+", book_text):
            return None
        return question

    chapter_lengths = BIBLE_CHAPTER_VERSE_COUNT[book]
    candidates = []
    for chapter, verse_count in chapter_lengths.items():
        prefix = str(chapter)
        verse_text = digits.removeprefix(prefix)
        if verse_text == digits or not 1 <= len(verse_text) <= 3 or verse_text.startswith("0"):
            continue
        verse = int(verse_text)
        last_verse = verse if end is None else end
        if 1 <= verse <= last_verse <= verse_count:
            candidates.append((chapter, verse))

    if len(candidates) != 1:
        return None
    chapter, verse = candidates[0]
    suffix = "" if end is None else f"-{end}"
    return f"{book} {chapter}:{verse}{suffix}"



def infer_intent(question: str) -> str:
    q = question.lower().strip()

    # 1. Direct scripture detection (verses, chapters)
    if any(char.isdigit() for char in q):
        return "DISPLAY"

    # 2. Explicit personal reflection detection (strict only)
    personal_indicators = [
        "how do i",
        "what should i",
        "how can i",
        "i am struggling",
        "i'm struggling",
        "i feel",
        "help me deal",
        "how should i",
        "what do i do",
    ]

    if any(phrase in q for phrase in personal_indicators):
        return "REFLECT"

    # 3. Default → scripture pipeline
    return "DISPLAY"

def resolve_why_anchor(existing_anchor: str | None, question: str) -> str:
    if not existing_anchor:
        return question

    if len(question) < 12:
        return existing_anchor

    return question


# ------------------------------------------------------------
# CORS preflight — MUST exist for browsers
# ------------------------------------------------------------
@router.options("/api/query")
def options_query():
    return Response(status_code=200)


# ------------------------------------------------------------
# WHY gate
# ------------------------------------------------------------
@router.get("/api/scripture/options")
def scripture_options():
    return {**catalog(), "reference_chapters": BIBLE_CHAPTER_VERSE_COUNT}


@router.post("/api/query", response_model=QueryDecision)
def handle_query(req: QueryRequest):
    question = (req.question or "").strip()

    # ------------------------------------------------------------
    # Tier 0 — Deterministic Crisis Detection (Structural Only)
    # Must execute BEFORE intent inference or routing.
    # ------------------------------------------------------------
    crisis_detected, crisis_type, crisis_confidence = detect_crisis(question)

    why_anchor = resolve_why_anchor(None, question)

    if len(question) < 3:
        return QueryDecision(
            decision="REDIRECT",
            message=(
                "I want to walk with you in this reflection. "
                "Could you share a little more about what you’re seeking?"
            ),
            why_anchor=why_anchor,
            redirect_count=1,
            crisis_detected=crisis_detected,
            crisis_type=crisis_type,
            crisis_confidence=crisis_confidence,
        )

    lookup = normalize_compact_reference(question)
    if lookup is None:
        return QueryDecision(
            decision="REDIRECT",
            message=_CLARIFY_REFERENCE,
            why_anchor=why_anchor,
            redirect_count=1,
            crisis_detected=crisis_detected,
            crisis_type=crisis_type,
            crisis_confidence=crisis_confidence,
        )


    intent = infer_intent(question)

    if intent in ("DISPLAY", "REFLECT"):
        if req.parent_execution is not None:
            parent = verify(req.parent_execution)
            selection = parent["resolved_scripture"]
            if req.scripture_option is not None and selection["option_id"] != req.scripture_option:
                raise HTTPException(422, "The passage selection conflicts with the original request.")
        else:
            selection = resolve(req.scripture_option, req.translation)
        return QueryDecision(
            decision="PROCEED",
            execution_payload=bind({
                "question": req.question if lookup == question else lookup,
                "translation": selection["edition_id"],
                "persona": req.persona,
                "want_commentary": req.want_commentary,
                "resolved_scripture": selection,
            }),
            why_anchor=why_anchor,
            crisis_detected=crisis_detected,
            crisis_type=crisis_type,
            crisis_confidence=crisis_confidence,
        )

    redirect_count = 1

    if redirect_count >= MAX_REDIRECTS:
        return QueryDecision(
            decision="STOP",
            message=(
                "I want to be careful not to assume too much. "
                "If you’d like, you can try rephrasing what you’re seeking, "
                "or choose a specific passage to explore."
            ),
            why_anchor=why_anchor,
            redirect_count=redirect_count,
            crisis_detected=crisis_detected,
            crisis_type=crisis_type,
            crisis_confidence=crisis_confidence,
        )

    return QueryDecision(
        decision="REDIRECT",
        message=(
            "I want to make sure I understand what you’re hoping to explore. "
            "Could you share a bit more about what’s prompting this question?"
        ),
        why_anchor=why_anchor,
        redirect_count=redirect_count,
        crisis_detected=crisis_detected,
        crisis_type=crisis_type,
        crisis_confidence=crisis_confidence,
    )

    
