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
                                        ("(iv) not acting; or (v) system malfunctions", 2),
                                        ("(b) A CI shall pay within twenty-one (21) calendar days or thirty (30) days", 1),
                                        ("Section 21 (3) of the Act and Rule 20 (3) (c) of the Rules", 0),
                                        ("disputes under the Act. (ii) complaints relating to staff", 1)])
def test_list_item_markers(text, count):
    from agents.RIA_agent.evidence import list_items
    assert len(list_items(text)) == count


# Failures seen on a credit-information circular: a mis-encoded currency sign,
# repeated picks, scope exclusions pasted into every statement, cross-page pages.
from agents.RIA_agent.evidence import ContextQuote, is_compound, locate, located, same_requirement

ENTITLEMENT = {"page": 1, "ref": "#/texts/3", "text": (
    "2. Accordingly, the Reserve Bank directs CIs: (a) Complainants shall be entitled to a compensation "
    "of ₹100 per calendar day in case their complaint is not resolved within thirty (30) calendar days.")}


def test_quote_with_mis_encoded_symbol_binds_on_its_wording():
    quote = ("(a) Complainants shall be entitled to a compensation of \t100 per calendar day in case their "
             "complaint is not resolved within thirty (30) calendar days.")
    start, end = locate(ENTITLEMENT["text"], quote)
    assert ENTITLEMENT["text"][start:end].startswith("(a) Complainants") and "₹100" in ENTITLEMENT["text"][start:end]
    rows, rejected = summarize([ENTITLEMENT], [pick(quote=quote)], "a" * 64)
    assert rejected == [] and rows[0]["citation"]["quote"] == ENTITLEMENT["text"][start:end]


@pytest.mark.parametrize("quote", ["compensation of 100 per day", "Complainants shall be entitled to a refund of 100"])
def test_wording_match_needs_every_word_and_enough_text(quote):
    assert locate(ENTITLEMENT["text"], quote) is None


def test_wording_match_must_be_unique():
    text = "Banks shall report the figures monthly. Banks shall report the figures monthly!"
    assert locate(text, "Banks shall report the figures monthly?") is None


SPLIT_PAGE = {"page": 1, "ref": "#/texts/5", "text": "Explanation of the period. (b) A CI shall pay compensation.",
              "bbox": {"l": 0.0, "t": 0.0, "r": 1.0, "b": 1.0, "coord_origin": "TOPLEFT"},
              "segments": [{"start": 0, "page": 1, "bbox": {"l": 0.0, "t": 0.0, "r": 1.0, "b": 1.0, "coord_origin": "TOPLEFT"}},
                           {"start": 27, "page": 2, "bbox": {"l": 0.0, "t": 0.0, "r": 2.0, "b": 2.0, "coord_origin": "TOPLEFT"}}]}


def test_citation_takes_the_page_its_quote_starts_on():
    rows, _ = summarize([SPLIT_PAGE], [pick(quote="(b) A CI shall pay compensation.")], "a" * 64)
    citation = rows[0]["citation"]
    assert citation["page"] == 2 and citation["bbox"]["r"] == 2.0 and "segments" not in citation
    assert located(SPLIT_PAGE, 0)["page"] == 1


def test_repeated_pick_for_the_same_span_is_a_duplicate():
    quote = "A bank shall send mandatory alerts for EBTs."
    rows, rejected = summarize([DIRECTION], [
        pick(quote=quote, statement="A bank must send mandatory alerts for EBTs, subject to the exclusions."),
        pick(quote=quote, statement="A bank must send mandatory alerts for EBTs, subject to the exclusions in para (n)."),
    ], "a" * 64)
    assert len(rows) == 1 and [r["reason"] for r in rejected] == ["duplicate"]


def test_distinct_duties_quoting_one_sentence_are_both_kept():
    quote = "A bank shall send mandatory alerts for EBTs."
    rows, rejected = summarize([DIRECTION], [
        pick(quote=quote, statement="A bank must send alerts for every electronic banking transaction."),
        pick(quote=quote, statement="A bank must register customers for SMS alerts before enabling EBT."),
    ], "a" * 64)
    assert len(rows) == 2 and rejected == []


def test_same_requirement_compares_wording():
    assert same_requirement("A CI must pay compensation within 21 days.", "A CI must pay compensation within 21 days, see para (n).")
    assert not same_requirement("A CI must pay compensation.", "A CI must inform the complainant of the delay.")
    assert not same_requirement("A bank must report fraud.", "A bank must report fraud and must also notify the police.")


TWO_DUTIES = {"page": 2, "ref": "#/texts/5", "text": (
    "(d) The complainant shall be advised by the CI of the action taken on the complaint. "
    "In cases of rejection, the reasons for rejection shall also be provided by the CI.")}


def test_two_duty_sentences_in_one_quote_are_compound_when_splitting():
    assert is_compound(TWO_DUTIES["text"])
    assert not is_compound("(d) The complainant shall be advised by the CI of the action taken on the complaint.")
    rows, rejected = summarize([TWO_DUTIES], [pick(quote=TWO_DUTIES["text"])], "a" * 64, split_compound=True)
    assert rows == [] and rejected[0]["reason"] == "compound"


DEFINITION = {"page": 3, "ref": "#/texts/6", "text": (
    "(i) The date of the resolution of the grievance shall be the date when the rectified report has been sent. "
    "(n) Non-Maintainability: The compensation framework shall not be applicable in the following cases.")}
EXAMPLE = {"page": 5, "ref": "#/texts/11", "text": "Compensation of ₹300 shall be provided by the CIC for delay of 3 days."}


def test_context_quotes_become_supporting_citations_and_fields():
    duty = SummarizedPick(
        index=0, area="customer_compensation_payment", duty_bearer="regulated_entity", modality="must",
        quote="(a) Complainants shall be entitled to a compensation of ₹100 per calendar day",
        statement="A CI must pay ₹100 per calendar day of delay beyond 30 calendar days.",
        deadline="within 30 calendar days of filing; resolution date is the date the rectified report is sent",
        exceptions="Not applicable to the cases in para (n).",
        context=[ContextQuote(role="definition", quote="The date of the resolution of the grievance shall be the date when the rectified report has been sent."),
                 ContextQuote(role="exception", quote="The compensation framework shall not be applicable in the following cases."),
                 ContextQuote(role="example", quote="Compensation of \t300 shall be provided by the CIC for delay of 3 days."),
                 ContextQuote(role="explanation", quote="This sentence appears nowhere in the document text.")])
    rows, rejected = summarize([ENTITLEMENT], [duty], "a" * 64, [ENTITLEMENT, DEFINITION, EXAMPLE])
    assert rejected == []
    row, = rows
    assert row["deadline"].startswith("within 30") and row["exceptions"].startswith("Not applicable")
    assert "para (n)" not in row["statement"]
    roles = [(c.get("role"), c["page"]) for c in row["citations"][1:]]
    assert roles == [("definition", 3), ("exception", 3), ("example", 5)]
    for citation in row["citations"]:
        assert citation["text"][citation["start"]:citation["end"]] == citation["quote"]
    assert row["regulatory_dependencies"][0].startswith("definition (page 3): The date of the resolution")
    assert row["unbound_context"] == [{"role": "explanation", "quote": "This sentence appears nowhere in the document text."}]


def test_named_party_becomes_the_responsible_entity():
    duty = pick(quote="A bank shall send mandatory alerts for EBTs.").model_copy(update={"party": "the issuing bank"})
    rows, _ = summarize([DIRECTION], [duty], "a" * 64)
    assert rows[0]["responsible_entities"] == "the issuing bank"
    rows, _ = summarize([DIRECTION], [pick(quote="A bank shall send mandatory alerts for EBTs.")], "a" * 64)
    assert rows[0]["responsible_entities"] == "regulated_entity"


def test_symbol_the_model_wrote_as_a_control_character_is_restored_in_its_text():
    from agents.RIA_agent.evidence import symbol_repairs
    quote = ("(a) Complainants shall be entitled to a compensation of \t100 per calendar day in case their "
             "complaint is not resolved within thirty (30) calendar days.")
    assert symbol_repairs(quote, quote.replace("\t", "₹")) == {"\t": "₹"}
    duty = pick(quote=quote, statement="A CI must pay \t100 per calendar day of delay.").model_copy(
        update={"conditions": "complaint unresolved after 30 days; \t100 per day", "party": "A CI"})
    rows, rejected = summarize([ENTITLEMENT], [duty], "a" * 64)
    assert rejected == []
    assert rows[0]["statement"] == "A CI must pay ₹100 per calendar day of delay."
    assert rows[0]["conditions"].endswith("₹100 per day")


def test_unexplained_control_characters_never_reach_the_artifact():
    duty = pick(quote="A bank shall send mandatory alerts for EBTs.", statement="A bank must send\x07 alerts.")
    rows, _ = summarize([DIRECTION], [duty], "a" * 64)
    assert rows[0]["statement"] == "A bank must send alerts."
