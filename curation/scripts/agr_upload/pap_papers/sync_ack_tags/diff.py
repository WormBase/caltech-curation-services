"""Compare a paper's expected tags with its ABC tags and list the deletes and creates."""
from typing import List, Optional, Set

from sync_ack_tags.constants import ABC_CLASSIFIER, ACK_FORM, ACK_PIPELINE, CALTECH_CLASSIFIER, \
    NOVELTY_CLASSIFICATION, REMOVAL_NOTES, classification_note
from sync_ack_tags.tags import author_key, pipeline_key


# validated by other tags; validated_right_self (the tag's own source) is not a validation to review
VALIDATED = {"validated_right", "validated_wrong", "validation_conflict"}


def _validated(tag: dict) -> bool:
    return any(tag.get(field) in VALIDATED
               for field in ("validation_by_author", "validation_by_professional_biocurator"))


def _delete(source: str, tag: dict, reason: str) -> dict:
    return {"action": "delete", "source": source, "tag": tag,
            "reason": ("VALIDATED; " if _validated(tag) else "") + reason}


def _create(source: str, tag: dict, reason: str) -> dict:
    return {"action": "create", "source": source, "tag": tag, "reason": reason}


def _update_note(source: str, tag: dict, note: Optional[str]) -> dict:
    return {"action": "update", "source": source, "tag": tag, "new_note": note or "", "reason": "note"}


def _diff(source: str, key, expected: List[dict], existing: List[dict], stale_reason: str,
          protect: Optional[Set[str]] = None) -> List[dict]:
    """per tag: delete ABC tags no expected tag matches, create expected tags no ABC tag matches; extra copies of a
    matching tag are left alone (spec amendment 7), so unchanged tags keep their ids and validations. Entity tags
    of a protected topic (one whose values did not all resolve) are never deleted."""
    protect = protect or set()
    expected_keys = {key(tag) for tag in expected}
    existing_keys = {key(tag) for tag in existing}
    actions = [_delete(source, tag, stale_reason)
               for tag in sorted(existing, key=lambda t: t.get("topic_entity_tag_id") or 0)
               if key(tag) not in expected_keys and not (tag.get("entity") and tag.get("topic") in protect)]
    created = set()
    for tag in expected:
        if key(tag) not in existing_keys and key(tag) not in created:
            created.add(key(tag))
            actions.append(_create(source, tag, "missing"))
    return actions


def diff_pipeline(expected: List[dict], existing: List[dict], protect: Optional[Set[str]] = None) -> List[dict]:
    return (_diff(ACK_PIPELINE, pipeline_key, expected, existing, "stale", protect)
            + classification_note_updates(expected, existing))


def _is_classification(tag: dict) -> bool:
    return not tag.get("entity") and tag.get("data_novelty") == NOVELTY_CLASSIFICATION


def _has_confidence(tag: dict) -> bool:
    return tag.get("confidence_level") not in (None, "") or tag.get("confidence_score") is not None


def _note_level(note: Optional[str]) -> Optional[str]:
    """the level of a classification note ("From <classifier> ... - original value: HIGH[, score 0.87]")"""
    if not note or "original value: " not in note:
        return None
    return note.split("original value: ", 1)[1].split(",", 1)[0]


def classification_note_updates(expected: List[dict], existing: List[dict]) -> List[dict]:
    """SCRUM-3873: a pipeline classification tag keeps the classifier's level and score in its note, not in
    confidence_level / confidence_score. A tag that still has them gets the note of its own level and score and the
    two fields cleared, in place, so it keeps its id and validations. Only the ABC-based pipeline wrote a score: a
    tag with one gets the ABC note, a tag with a level only the Caltech NN one. A tag whose level changed since in
    the Caltech data (its key, without the level, still matches) gets the expected note. With no expected tags (a
    paper processed after the cutoff) only the conversion is done."""
    notes = {pipeline_key(tag): tag.get("note") for tag in expected if _is_classification(tag)}
    actions = []
    for tag in sorted(existing, key=lambda t: t.get("topic_entity_tag_id") or 0):
        if not _is_classification(tag):
            continue
        has_confidence = _has_confidence(tag)
        score = tag.get("confidence_score")
        classifier = CALTECH_CLASSIFIER if score is None else ABC_CLASSIFIER
        note = classification_note(tag.get("confidence_level"), score, classifier) if has_confidence else _note(tag)
        target = notes.get(pipeline_key(tag))
        if target is not None and _note_level(note) != _note_level(target):
            note = target  # the level changed: a score kept from the tag would belong to the old level
        if has_confidence or note != _note(tag):
            actions.append(dict(_update_note(ACK_PIPELINE, tag, note), reason="classification note"))
    return actions


def diff_author(expected: List[dict], existing: List[dict], protect: Optional[Set[str]] = None) -> List[dict]:
    """per tag as well (not delete-all-and-recreate): the end state is the same and unchanged author tags keep
    their validations"""
    return _diff(ACK_FORM, author_key, expected, existing, "stale" if expected else "no ACKnowledge author data",
                 protect) + _entity_note_updates(expected, existing)


def _entity_note_updates(expected: List[dict], existing: List[dict]) -> List[dict]:
    """the author entity tags are matched without their note (author_key), so a tag the Perl scripts created keeps
    its id and validations; its note (none, the Perl scripts' e.g. "from ACKnowledge afp_genestudied", or the whole
    section list the sync wrote before SCRUM-3873) is then set to the sync's, the tag's own entity as the author
    entered it, so every contributor's tag of an entity carries the same note. Every matching copy is updated."""
    notes = {author_key(tag): _note(tag) for tag in expected if tag.get("entity")}
    return [_update_note(ACK_FORM, tag, notes[author_key(tag)])
            for tag in sorted(existing, key=lambda t: t.get("topic_entity_tag_id") or 0)
            if tag.get("entity") and author_key(tag) in notes and _note(tag) != notes[author_key(tag)]]


def _note(tag: dict) -> Optional[str]:
    return tag.get("note") or None


def diff_paper_editor(source: str, expected: List[dict], existing: List[dict]) -> List[dict]:
    """only the sync's own tags of a paper editor source (negated, with one of REMOVAL_NOTES) are compared, so the
    paper editor's own tags are never deleted. The note is part of the key, so a removal whose note changed (e.g.
    confirmed as a merge) is replaced"""
    own = [tag for tag in existing if tag.get("negated") and tag.get("note") in REMOVAL_NOTES]
    return _diff(source, _paper_editor_key, expected, own, "stale")


def _paper_editor_key(tag: dict):
    return author_key(tag) + (tag.get("note"),)
