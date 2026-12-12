import json
import pytest
from agents.RIA_agent.document_pipeline import Budget, Document, ConfigurationError, runtime_budget


def block(ref, text, **kwargs):
    return {"ref":ref,"text":text,"page":1,"kind":"page_markdown",**kwargs}


def cost(messages):
    return sum(len(m["content"]) for m in messages)


def doc(blocks, limit=10000):
    return Document(blocks,"untrusted source",Budget(limit,300,cost))


def test_full_context_on_output_split():
    d = doc([block("a","# Heading"),block("b","nested list\n  * detail"),block("c","continued",page=2)])
    calls = []
    def extract(targets,messages):
        entries = json.loads(messages[-1]["content"])
        assert [e["ref"] for e in entries] == d.refs
        assert [e["index"] for e in entries if e["role"] == "target"] == list(range(len(targets)))
        assert all("index" not in e for e in entries if e["role"] == "context")
        calls.append(len(targets))
        return ([], "output limit" if len(targets)>1 else None)
    report = d.execute(extract)["reconciliation"]
    assert calls[0]==3
    assert all(c["full_document"] and not c["issues"] for c in report["chunks"])
    assert report["sources"][2]["parent"]=="a"


def test_large_document_oversized_unit_and_missing_context_only_affect_own_chunks():
    blocks=[block("a","alone"),block("b","x"*2000),block("c","bad",required_refs=["absent"]),
            block("d","bad parent",parent_ref="d"),block("e","standalone")]
    d=doc(blocks,450)
    report=d.execute(lambda targets,messages:([],None))["reconciliation"]
    chunks=report["chunks"]
    assert sorted(r for c in chunks for r in c["primary"])==sorted(d.refs)
    for ref in ("b","c","d"):
        assert any(ref in c["primary"] and c["issues"] for c in chunks)
    assert any("a" in c["primary"] and not c["issues"] for c in chunks)
    assert all(c["tokens"]<=450 for c in chunks if not c["issues"])


def test_table_headers_footnotes_links_and_continuations():
    d=doc([block("h","## Details"),block("a","value[^n]",table={"id":"t"},kind="table_header"),
           block("b","row",table={"id":"t"},kind="table_row"),
           block("n","[^n]: detail"),block("p","see [Details](#details)",page=2)])
    assert d.required[2] >= {0,1}
    assert 3 in d.required[1]
    assert d.required[4] >= {0,3}
    c=d.child([2])
    assert len(set(c.context))==len(c.context)
    assert 1 in c.context


def test_source_integrity_and_coverage():
    d=doc([block("a","original")])
    c,=d.plan()
    with pytest.raises(ValueError,match="coverage"):
        d.reconcile([c,c])
    c.messages[-1]["content"]=c.messages[-1]["content"].replace("original","changed")
    with pytest.raises(ValueError,match="integrity"):
        d.reconcile([c])


def test_missing_tokenizer_configuration(monkeypatch):
    monkeypatch.delenv("LLM_TOKENIZER_PATH",raising=False)
    with pytest.raises(ConfigurationError,match="LLM_TOKENIZER_PATH"):
        runtime_budget("unknown")



def test_model_payload_excludes_layout_geometry_and_empty_fields():
    d = doc([block("a", "Banks shall report.", heading=None,
                   bbox={"l": 0, "t": 0, "r": 1, "b": 1, "coord_origin": "TOPLEFT"})])
    c, = d.plan()
    entry, = json.loads(c.messages[-1]["content"])
    assert set(entry) == {"ref", "page", "kind", "text", "order", "role", "index"}
    d.reconcile([c])


@pytest.mark.parametrize("name,value", [("LLM_REASONING", "extreme"), ("LLM_STRUCTURED_OUTPUT", "xml"),
                                        ("LLM_TIMEOUT_SECONDS", "0"), ("LLM_TIMEOUT_SECONDS", "soon")])
def test_invalid_model_settings_are_configuration_errors(monkeypatch, name, value):
    from agents.RIA_agent.document_pipeline import model_settings
    monkeypatch.setenv(name, value)
    with pytest.raises(ConfigurationError, match=name):
        model_settings()


def test_model_settings_defaults(monkeypatch):
    from agents.RIA_agent.document_pipeline import model_settings
    for name in ("LLM_REASONING", "LLM_STRUCTURED_OUTPUT", "LLM_TIMEOUT_SECONDS"):
        monkeypatch.delenv(name, raising=False)
    settings = model_settings()
    assert (settings.reasoning, settings.structured_output, settings.timeout) == (None, "json_object", 60)
