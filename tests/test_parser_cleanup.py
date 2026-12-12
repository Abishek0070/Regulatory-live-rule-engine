import pytest
from agents.RIA_agent.document_parser import clean


def block(page, text, kind="page_markdown", **extra):
    return {"ref": "#/texts/x", "page": page, "heading": None, "kind": kind, "text": text,
            "bbox": {"l": 0.0, "t": 0.0, "r": 10.0, "b": 10.0, "coord_origin": "TOPLEFT"}, **extra}


def texts(blocks):
    return [b["text"] for b in blocks]


def test_layout_residue_is_removed_and_refs_renumbered():
    result = clean([block(1, "![](img_p1_1.png)"), block(1, "A bank shall report."), block(1, "---"),
                    block(1, "2"), block(2, "- 3 -"), block(2, "Page 4 of 9"), block(2, "Banks shall file.")])
    assert texts(result) == ["A bank shall report.", "Banks shall file."]
    assert [b["ref"] for b in result] == ["#/texts/0", "#/texts/1"]


def test_sentence_split_by_page_break_is_rejoined():
    result = clean([block(1, "7. No charge shall apply if the facility gets closed on"), block(1, "2"),
                    block(2, "the due date."), block(2, "8. Banks shall disclose charges.")])
    assert texts(result) == ["7. No charge shall apply if the facility gets closed on the due date.",
                             "8. Banks shall disclose charges."]
    assert result[0]["page"] == 1


def test_unfinished_line_on_same_page_is_rejoined():
    result = clean([block(1, "(1) These Directions shall be called the Banking (Conduct -"),
                    block(1, "Responsible Lending) Directions, 2026.")])
    assert texts(result) == ["(1) These Directions shall be called the Banking (Conduct - "
                             "Responsible Lending) Directions, 2026."]


@pytest.mark.parametrize("next_text", ["c) In some cases lenders collected instalments in advance.",
                                       "(iv) not acting on a customer notification.",
                                       "The bank shall report."])
def test_new_item_after_page_break_is_not_joined_to_page_furniture(next_text):
    footer = "Department of Supervision, Central Office, Mumbai e-mail: help@example.org"
    result = clean([block(1, "2. Practices observed are listed below."), block(1, footer), block(2, next_text)])
    assert texts(result)[-1] == next_text


def test_running_header_repeated_on_page_edges_is_removed():
    result = clean([block(1, "CENTRAL BANK - Circular 12"), block(1, "Banks shall report."),
                    block(2, "CENTRAL BANK - Circular 13"), block(2, "Banks shall file.")])
    assert texts(result) == ["Banks shall report.", "Banks shall file."]


def test_headings_tables_and_rows_are_never_merged():
    table = {"id": "1/0", "row": 0, "cells": []}
    result = clean([block(1, "Lead-in without a full stop"), block(1, "## Section 2"),
                    block(1, "Row text", kind="table_header", table=table), block(1, "<table><tr></tr></table>")])
    assert len(result) == 4


def test_document_of_residue_only_is_rejected():
    with pytest.raises(ValueError):
        clean([block(1, "---"), block(1, "1")])


def test_numbered_list_joins_its_lead_in_and_continues_across_pages():
    result = clean([block(1, "76B. The bank shall put in place:"), block(1, "(1) secure systems;"),
                    block(1, "4"), block(2, "*(2) fraud detection; and*"), block(2, "77. Banks shall report.")])
    assert texts(result) == ["76B. The bank shall put in place: (1) secure systems; *(2) fraud detection; and*",
                             "77. Banks shall report."]


def test_list_item_after_finished_sentence_or_footer_stays_separate():
    result = clean([block(1, "2. Practices are listed below."), block(1, "Department of Supervision, Mumbai"),
                    block(2, "(c) Collecting instalments in advance.")])
    assert texts(result)[-1] == "(c) Collecting instalments in advance."


def test_join_across_pages_records_where_each_page_starts():
    result = clean([block(1, "(i) the bank shall update the information by making an appropriate"),
                    block(2, "correction within thirty days.")])
    joined, = result
    second = joined["text"].index("correction")
    assert joined["page"] == 1
    assert [(s["start"], s["page"]) for s in joined["segments"]] == [(0, 1), (second, 2)]


def test_open_clause_continues_onto_next_page_even_after_a_number():
    result = clean([block(3, "(n) disputes for which no remedy has been provided under the Act of"),
                    block(3, "2004, the Rules and CICRA,"), block(4, "2005, such disputes shall be settled by arbitration.")])
    assert texts(result) == ["(n) disputes for which no remedy has been provided under the Act of 2004, the Rules and CICRA, "
                             "2005, such disputes shall be settled by arbitration."]
    assert [s["page"] for s in result[0]["segments"]] == [3, 4]


def test_numbered_paragraph_after_unfinished_text_starts_a_new_block():
    result = clean([block(4, "Yours faithfully, Chief General Manager"), block(4, "3. Banks shall comply.")])
    assert texts(result) == ["Yours faithfully, Chief General Manager", "3. Banks shall comply."]
    assert "segments" not in result[0]
