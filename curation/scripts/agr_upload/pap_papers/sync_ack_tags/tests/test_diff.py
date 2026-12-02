from sync_ack_tags.diff import diff_author, diff_pipeline
from sync_ack_tags.tags import make_tag

PIPE = {"source_method": "ACKnowledge_pipeline", "created_by": "ACKnowledge_pipeline"}


def abc(tag_id, **fields):
    method = fields.pop("method", "ACKnowledge_pipeline")
    return dict(fields, topic_entity_tag_id=tag_id, tag_source={"source_method": method})


def expected(**fields):
    return make_tag(**dict(PIPE, **fields))


NEG_STRAIN = {"topic": "ATP:0000027", "negated": True, "data_novelty": "ATP:0000334"}


def test_pipeline_duplicates_are_left_alone():
    existing = [abc(1, **NEG_STRAIN), abc(2, **NEG_STRAIN)]
    assert diff_pipeline([expected(**NEG_STRAIN)], existing) == []


def test_pipeline_stale_and_missing():
    gene = {"topic": "ATP:0000005", "entity_type": "ATP:0000005", "entity": "WB:WBGene1", "negated": False,
            "data_novelty": "ATP:0000334", "species": "NCBITaxon:6239"}
    actions = diff_pipeline([expected(**gene)], [abc(1, **NEG_STRAIN)])
    assert [(a["action"], a["reason"]) for a in actions] == [("delete", "stale"), ("create", "missing")]
    assert actions[0]["tag"]["topic_entity_tag_id"] == 1


def test_pipeline_equal_sets():
    assert diff_pipeline([expected(**NEG_STRAIN)], [abc(1, **NEG_STRAIN, created_by="x", note="n")]) == []


def author(who, **fields):
    return make_tag(source_method="ACKnowledge_form", created_by=who, **fields)


def abc_author(tag_id, who, **fields):
    return abc(tag_id, method="ACKnowledge_form", created_by=who, **fields)


def test_author_equal_sets_in_any_order():
    exp = [author("WBPerson1", **NEG_STRAIN), author("WBPerson1", topic="ATP:0000082", negated=False,
                                                     data_novelty="ATP:0000335")]
    existing = [abc_author(2, "WBPerson1", topic="ATP:0000082", negated=False, data_novelty="ATP:0000335"),
                abc_author(1, "WBPerson1", **NEG_STRAIN)]
    assert diff_author(exp, existing) == []


def test_author_added_tag_is_only_created():
    exp = [author("WBPerson1", **NEG_STRAIN), author("WBPerson2", **NEG_STRAIN)]
    existing = [abc_author(1, "WBPerson1", **NEG_STRAIN)]
    actions = diff_author(exp, existing)
    assert [(a["action"], a["reason"], a["tag"]["created_by"]) for a in actions] == [
        ("create", "missing", "WBPerson2")]


def test_author_changed_tag_is_replaced_and_the_rest_kept():
    flag = {"topic": "ATP:0000082", "negated": False, "data_novelty": "ATP:0000335"}
    exp = [author("WBPerson1", **NEG_STRAIN), author("WBPerson1", **dict(flag, negated=True))]
    existing = [abc_author(1, "WBPerson1", **NEG_STRAIN), abc_author(2, "WBPerson1", **flag)]
    actions = diff_author(exp, existing)
    assert [(a["action"], a["reason"]) for a in actions] == [("delete", "stale"), ("create", "missing")]
    assert actions[0]["tag"]["topic_entity_tag_id"] == 2


def test_author_extra_copy_is_left_alone():
    existing = [abc_author(1, "WBPerson1", **NEG_STRAIN), abc_author(2, "WBPerson1", **NEG_STRAIN)]
    assert diff_author([author("WBPerson1", **NEG_STRAIN)], existing) == []


def test_author_no_data_deletes_everything():
    actions = diff_author([], [abc_author(1, "unknown_author", **NEG_STRAIN)])
    assert [(a["action"], a["reason"]) for a in actions] == [("delete", "no ACKnowledge author data")]


def test_validated_deletes_are_flagged():
    stale = abc(1, **NEG_STRAIN, validation_by_professional_biocurator="validated_right")
    actions = diff_pipeline([], [stale])
    assert actions[0]["reason"] == "VALIDATED; stale"
    author_stale = abc_author(1, "WBPerson1", **NEG_STRAIN, validation_by_author="validated_wrong")
    assert diff_author([], [author_stale])[0]["reason"].startswith("VALIDATED; ")


GENE = {"topic": "ATP:0000005", "entity_type": "ATP:0000005", "entity": "WB:WBGene1", "negated": False,
        "data_novelty": "ATP:0000334", "species": "NCBITaxon:6239"}
LIST_NOTE = "dpy-5 ( WB:WBGene1 )"


def test_author_entity_note_is_updated_in_place():
    exp = [author("WBPerson1", note=LIST_NOTE, **GENE), author("WBPerson2", note=LIST_NOTE, **GENE)]
    existing = [abc_author(1, "WBPerson1", note="from ACKnowledge afp_genestudied", **GENE),
                abc_author(2, "WBPerson2", **GENE),
                abc_author(3, "WBPerson2", note=LIST_NOTE, **GENE)]
    actions = diff_author(exp, existing)
    assert [(a["action"], a["tag"]["topic_entity_tag_id"], a["new_note"]) for a in actions] == [
        ("update", 1, LIST_NOTE), ("update", 2, LIST_NOTE)]


def test_section_list_note_is_rewritten_to_each_tag_own_entity():
    """SCRUM-3873: a note that lists the whole section becomes, on every tag, only that tag's entity"""
    gene2 = dict(GENE, entity="WB:WBGene2")
    section = "dpy-5 ( WB:WBGene1 )\nunc-1 ( WB:WBGene2 )"
    exp = [author("WBPerson1", note=LIST_NOTE, **GENE), author("WBPerson1", note="unc-1 ( WB:WBGene2 )", **gene2)]
    existing = [abc_author(1, "WBPerson1", note=section, **GENE),
                abc_author(2, "WBPerson1", note=section, **gene2)]
    actions = diff_author(exp, existing)
    assert [(a["action"], a["tag"]["topic_entity_tag_id"], a["new_note"]) for a in actions] == [
        ("update", 1, LIST_NOTE), ("update", 2, "unc-1 ( WB:WBGene2 )")]


def test_author_entity_note_matching_gives_no_update():
    assert diff_author([author("WBPerson1", note=LIST_NOTE, **GENE)],
                       [abc_author(1, "WBPerson1", note=LIST_NOTE, **GENE)]) == []


def test_author_entity_without_expected_note_clears_the_note():
    removed = dict(GENE, negated=True)
    actions = diff_author([author("WBPerson1", **removed)],
                          [abc_author(1, "WBPerson1", note="from ACKnowledge", **removed)])
    assert [(a["action"], a["new_note"]) for a in actions] == [("update", "")]


def test_stale_entity_tag_is_deleted_not_updated():
    actions = diff_author([author("WBPerson1", note=LIST_NOTE, **GENE)],
                          [abc_author(1, "WBPerson2", note="x", **GENE)])
    assert [a["action"] for a in actions] == ["delete", "create"]


# SCRUM-3873: the classification tags keep the classifier's level and score in their note
NOTE = "From Caltech NN classification (positive if >= MEDIUM) - original value: "
ABC_NOTE = "From ABC classification (positive if >= MEDIUM) - original value: "
RNAI = {"topic": "ATP:0000082", "negated": False, "data_novelty": "ATP:0000335"}


def test_classification_level_moves_to_the_note_in_place():
    actions = diff_pipeline([expected(**RNAI, note=NOTE + "HIGH")], [abc(1, **RNAI, confidence_level="HIGH")])
    assert [(a["action"], a["tag"]["topic_entity_tag_id"], a["new_note"], a["reason"]) for a in actions] == [
        ("update", 1, NOTE + "HIGH", "classification note")]


def test_classification_score_is_kept_in_the_note():
    actions = diff_pipeline([expected(**RNAI, note=NOTE + "HIGH")],
                            [abc(1, **RNAI, confidence_level="HIGH", confidence_score=0.871)])
    assert [a["new_note"] for a in actions] == [ABC_NOTE + "HIGH, score 0.87"]
    # once converted, the note is kept and nothing more is done
    assert diff_pipeline([expected(**RNAI, note=NOTE + "HIGH")],
                         [abc(1, **RNAI, note=ABC_NOTE + "HIGH, score 0.87")]) == []


def test_classification_level_changed_gets_the_expected_note():
    actions = diff_pipeline([expected(**RNAI, note=NOTE + "MEDIUM")],
                            [abc(1, **RNAI, confidence_level="HIGH", confidence_score=0.9)])
    assert [a["new_note"] for a in actions] == [NOTE + "MEDIUM"]
    actions = diff_pipeline([expected(**RNAI, note=NOTE + "MEDIUM")], [abc(1, **RNAI, note=NOTE + "HIGH")])
    assert [a["new_note"] for a in actions] == [NOTE + "MEDIUM"]


def test_classification_converted_without_expected_tags():
    """a paper of the ABC-based pipeline (after the cutoff): converted, never deleted"""
    from sync_ack_tags.diff import classification_note_updates
    existing = [abc(1, **RNAI, confidence_level="LOW", confidence_score=0.4), abc(2, **NEG_STRAIN),
                abc(3, **RNAI, note=NOTE + "HIGH")]
    actions = classification_note_updates([], existing)
    assert [(a["action"], a["tag"]["topic_entity_tag_id"], a["new_note"]) for a in actions] == [
        ("update", 1, ABC_NOTE + "LOW, score 0.40")]
