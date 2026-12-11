import pytest
from agents.RIA_agent.evidence import select, summarize, Pick, Selection, SummarizedPick

def test_model_cannot_supply_a_string_ambiguity_flag():
    with pytest.raises(ValueError):
        Selection.model_validate_json('{"picks":[],"ambiguous":"false"}')

def test_only_source_quote():
    block={"page":1,"ref":"#/texts/2","text":"Banks shall report.","heading":"Returns"}
    p=Pick(index=0,quote=block["text"],area="reporting")
    a=select([block],[p],"a"*64)
    assert a==select([block],[p],"a"*64)
    assert a[0]["citation"]["document_sha256"]=="a"*64
    revised=select([block],[p],"b"*64)
    assert revised[0]["obligation_id"]!=a[0]["obligation_id"]
    assert revised[0]["citation"]["document_sha256"]=="b"*64
    with pytest.raises(ValueError):
        select([block],[p.model_copy(update={"quote":"Invented deadline"})],"a"*64)


LETTERHEAD = {"page": 1, "ref": "#/texts/1", "text": "भारतीय रिज़र्व वैंक"}
DIRECTION = {"page": 2, "ref": "#/texts/17", "text":
             "***76A.*** *A bank shall send mandatory alerts for EBTs.*\n"
             "***76B.*** *These Directions shall apply to commercial banks.*"}


def pick(index=0, *, quote, duty_bearer="regulated_entity", modality="must", statement="A bank shall act."):
    return SummarizedPick(index=index, area="transaction_alerts", duty_bearer=duty_bearer,
                          modality=modality, quote=quote, statement=statement)


def test_quote_binds_to_exact_span_despite_markdown_emphasis():
    rows, rejected = summarize([DIRECTION], [pick(quote="A bank shall send mandatory alerts for EBTs.")], "a" * 64)
    assert rejected == []
    citation, = (row["citation"] for row in rows)
    assert citation["text"][citation["start"]:citation["end"]] == citation["quote"]
    assert citation["quote"].startswith("A bank shall send") and citation["start"] > 0
    assert rows[0]["requirement_type"] == "must" and rows[0]["responsible_entities"] == "regulated_entity"


def test_obligation_from_other_block_is_rejected_as_ungrounded():
    # The observed failure: a real duty pinned to the letterhead target.
    rows, rejected = summarize([LETTERHEAD], [pick(quote="A bank shall send mandatory alerts for EBTs.")], "a" * 64)
    assert rows == [] and [r["reason"] for r in rejected] == ["ungrounded"]


@pytest.mark.parametrize("duty_bearer,modality", [
    ("regulated_entity", "applicability"), ("regulated_entity", "may"), ("customer", "must"),
    ("regulator", "must"), ("regulated_entity", "form_field"), ("other", "informational"),
])
def test_non_obligations_are_filtered(duty_bearer, modality):
    rows, rejected = summarize([DIRECTION], [pick(
        quote="These Directions shall apply to commercial banks.",
        duty_bearer=duty_bearer, modality=modality)], "a" * 64)
    assert rows == [] and [r["reason"] for r in rejected] == ["non_obligation"]


def test_quote_matches_rendered_text_of_markdown_links_and_tags():
    block = {"page": 3, "ref": "#/texts/42", "text":
             "***76G.*** *A bank shall advise customers to lodge a complaint through* "
             "[<u>*National Cyber*</u>](https://cybercrime.gov.in/Default.aspx) [<u>*Crime Reporting Portal*</u>]"
             "(https://cybercrime.gov.in/Default.aspx) *as per* <u>Annex II(1)</u>."}
    quote = ("A bank shall advise customers to lodge a complaint through National Cyber "
             "Crime Reporting Portal as per Annex II(1).")
    rows, rejected = summarize([block], [pick(quote=quote)], "a" * 64)
    assert rejected == []
    citation = rows[0]["citation"]
    assert citation["text"][citation["start"]:citation["end"]] == citation["quote"]
    assert "cybercrime.gov.in" in citation["quote"]


def test_exact_quote_on_adjacent_target_is_reattached():
    neighbour = {"page": 8, "ref": "#/texts/73", "text": "Complaints involving fraudulent EBTs"}
    rows, rejected = summarize([neighbour, DIRECTION],
                               [pick(index=0, quote="A bank shall send mandatory alerts for EBTs.")], "a" * 64)
    assert rejected == []
    assert rows[0]["citation"]["ref"] == "#/texts/17"
    assert rows[0]["citation"]["model_cited_ref"] == "#/texts/73"


def test_quote_in_several_targets_is_not_reattached():
    copy = {**DIRECTION, "ref": "#/texts/18"}
    _, rejected = summarize([LETTERHEAD, DIRECTION, copy],
                            [pick(quote="A bank shall send mandatory alerts for EBTs.")], "a" * 64)
    assert [r["reason"] for r in rejected] == ["ungrounded"]


@pytest.mark.parametrize("text", [
    "***76G.*** *To facilitate the same, the bank shall: (1) provide customers with 24x7 access through a dedicated*",
    "*toll-free helpline for reporting fraudulent EBTs, the bank shall: (1) provide customers with 24x7 access.*",
])
def test_sentence_split_by_page_break_binds_contained_part(text):
    block = {"page": 6, "ref": "#/texts/42", "text": text}
    quote = ("To facilitate the same, the bank shall: (1) provide customers with 24x7 access through a "
             "dedicated toll-free helpline for reporting fraudulent EBTs, the bank shall: (1) provide customers with 24x7 access.")
    rows, rejected = summarize([block], [pick(quote=quote)], "a" * 64)
    assert rejected == []
    citation = rows[0]["citation"]
    assert citation["partial_quote"] is True
    assert citation["text"][citation["start"]:citation["end"]] == citation["quote"]
    assert len(citation["quote"]) >= 40


def test_short_overlap_at_block_edge_does_not_ground():
    block = {"page": 6, "ref": "#/texts/42", "text": "Unrelated text ending with the bank shall"}
    _, rejected = summarize([block], [pick(quote="the bank shall pay compensation within five calendar days of receipt.")],
                            "a" * 64)
    assert [r["reason"] for r in rejected] == ["ungrounded"]


def test_tiny_quotes_do_not_ground():
    _, rejected = summarize([DIRECTION], [pick(quote="bank")], "a" * 64)
    assert [r["reason"] for r in rejected] == ["ungrounded"]


FINDING = {"page": 1, "ref": "#/texts/3", "text":
           "2. Supervisors found these practices:\na) Charging interest from the date of sanction "
           "rather than the date of disbursement."}
DIRECTIVE = {"page": 2, "ref": "#/texts/5", "text":
             "4. All lenders are directed to review their practices and address the issues highlighted above."}


def finding(authority):
    return SummarizedPick(index=0, area="loan_pricing", basis="finding", duty_bearer="regulated_entity",
                          modality="must_not", authority_quote=authority,
                          quote="Charging interest from the date of sanction rather than the date of disbursement.",
                          statement="A lender must not charge interest before the date of disbursement.")


def test_finding_binds_quote_and_directive_as_supporting_citation():
    rows, rejected = summarize([FINDING], [finding(
        "All lenders are directed to review their practices and address the issues highlighted above.")],
        "a" * 64, [FINDING, DIRECTIVE])
    assert rejected == []
    row, = rows
    assert row["basis"] == "finding" and row["citation"]["ref"] == "#/texts/3"
    primary, authority = row["citations"]
    assert primary is row["citation"] and authority["ref"] == "#/texts/5"
    assert authority["text"][authority["start"]:authority["end"]] == authority["quote"]


@pytest.mark.parametrize("authority", [None, "Lenders shall refund all interest."])
def test_finding_without_bindable_directive_is_unauthorised(authority):
    rows, rejected = summarize([FINDING], [finding(authority)], "a" * 64, [FINDING, DIRECTIVE])
    assert rows == [] and [r["reason"] for r in rejected] == ["unauthorised"]


def test_condition_clause_is_not_published():
    rows, rejected = summarize([DIRECTION], [pick(
        quote="These Directions shall apply to commercial banks.", modality="condition")], "a" * 64)
    assert rows == [] and [r["reason"] for r in rejected] == ["non_obligation"]


CONTROLS = {"page": 4, "ref": "#/texts/14", "text":
            "***76B.*** *The bank shall put in place: (1) appropriate systems to ensure safety of payments; "
            "(2) robust fraud detection mechanism; (3) a customer awareness programme.*"}


def test_quote_spanning_several_list_items_is_compound_when_splitting():
    whole = pick(quote="(1) appropriate systems to ensure safety of payments; (2) robust fraud detection mechanism;")
    rows, rejected = summarize([CONTROLS], [whole], "a" * 64, split_compound=True)
    assert rows == [] and [r["reason"] for r in rejected] == ["compound"]
    # Without splitting (the final pass) the same pick is published rather than lost.
    rows, rejected = summarize([CONTROLS], [whole], "a" * 64)
    assert len(rows) == 1 and rejected == []


@pytest.mark.parametrize("quote", ["(2) robust fraud detection mechanism;",
                                   "The bank shall put in place: (1) appropriate systems to ensure safety of payments;"])
def test_single_item_or_lead_in_with_one_item_is_atomic(quote):
    rows, rejected = summarize([CONTROLS], [pick(quote=quote)], "a" * 64, split_compound=True)
    assert len(rows) == 1 and rejected == []


@pytest.mark.parametrize("text,count", [("as defined in Section 2(c) of the Act and paragraph 76T(1) below", 0),
                                        ("a) charging interest early; b) charging for the whole month", 2),
                                        ("(iv) not acting; or (v) system malfunctions", 2)])
def test_list_item_markers(text, count):
    from agents.RIA_agent.evidence import list_items
    assert len(list_items(text)) == count
