import json
import re
import sys
import io
import os
import signal
import asyncio
from statistics import median
from fastapi import FastAPI, Request, HTTPException

LIMIT = 16 * 1024 * 1024


def parse_ocria(data):
    from liteparse import LiteParse

    pages = LiteParse(ocr_backend="ocria-nano", output_format="markdown", max_pages=251,
                      keep_headers_footers=True, num_workers=2).parse(data).pages
    if not 0 < len(pages) <= 250:
        raise ValueError("Unsupported page count")
    blocks = []
    for number, page in enumerate(pages, 1):
        if not page.markdown.strip():
            raise ValueError("Empty OCR page")
        for paragraph in re.split(r"\n\s*\n", page.markdown.strip()):
            blocks.append(dict(ref=f"#/texts/{len(blocks)}", page=number, heading=None,
                               kind="page_markdown", text=paragraph,
                               bbox=dict(l=0., t=0., r=page.width, b=page.height, coord_origin="TOPLEFT")))
    return blocks


NUMBERED_PARAGRAPH = re.compile(r"^[“\"]?(?:\d+[A-Z]?\.|\((?:\d+|[a-z]+)\))\s", re.I)


def page_blocks(lines, page, first_index):
    blocks = []
    previous = None
    for line in lines:
        text = " ".join(line["text"].split())
        if not text:
            continue
        bounds = dict(l=line["x0"], t=line["top"], r=line["x1"], b=line["bottom"],
                      coord_origin="TOPLEFT")
        begins_paragraph = (
            previous is None
            or line.get("kind","text") != "text"
            or previous.get("kind","text") != "text"
            or abs(line["x0"]-previous["x0"]) > 18
            or re.match(r"^\d+(?:\.\d+)+\s",text)
            or NUMBERED_PARAGRAPH.match(text)
            or line["top"] - previous["bottom"] > max(5, previous["bottom"] - previous["top"])
            or len(blocks[-1]["text"]) + len(text) > 2400
        )
        # A wrapped cell may occupy several visual lines of one physical row.
        if previous and line.get("table") and line["table"] == previous.get("table"):
            begins_paragraph = False
        if begins_paragraph:
            blocks.append(dict(ref=f"#/texts/{first_index + len(blocks)}", page=page,
                               heading=None, kind=line.get("kind","text"), text=text, bbox=bounds, **({"table":line["table"]} if "table" in line else {})))
        else:
            current = blocks[-1]
            current["text"] += " " + text
            box = current["bbox"]
            box.update(l=min(box["l"], bounds["l"]), t=min(box["t"], bounds["t"]),
                       r=max(box["r"], bounds["r"]), b=max(box["b"], bounds["b"]))
        previous = line
    if not blocks:
        raise ValueError(f"Page {page} has no extractable text")
    return blocks


def parse_pdfplumber(data):
    import pdfplumber

    if len(data) > 16 * 1024 * 1024:
        raise ValueError("Oversized PDF")
    blocks = []
    with pdfplumber.open(io.BytesIO(data)) as document:
        if not 0 < len(document.pages) <= 250:
            raise ValueError("Unsupported page count")
        for page in document.pages:
            lines = page.extract_text_lines(return_chars=True)
            tables = []
            for number, table in enumerate(page.find_tables()):
                matrix = table.extract()
                if not matrix or not table.rows:
                    raise ValueError("Incomplete table")
                for row_no, (row, values) in enumerate(zip(table.rows, matrix, strict=True)):
                    cells = [dict(column=j, header=matrix[0][j], text=value,
                                  bbox=list(box) if box else None)
                             for j,(value,box) in enumerate(zip(values,row.cells,strict=True))]
                    tables.append((row.bbox, dict(id=f"{page.page_number}/{number}", row=row_no, cells=cells)))
            typical = median([float(c["size"]) for c in page.chars] or [10])
            for line in lines:
                chars = line.pop("chars", [])
                height = median([float(c["size"]) for c in chars] or [typical])
                for (left, top, right, bottom), metadata in tables:
                    if top <= (line["top"]+line["bottom"])/2 <= bottom and line["x0"] < right and line["x1"] > left:
                        line["table"] = metadata
                        line["kind"] = "table_header" if metadata["row"] == 0 else "table_row"
                        break
                else:
                    if height > typical*1.15 or chars and all("bold" in c["fontname"].lower() for c in chars):
                        line["kind"] = "heading"
                    elif height < typical*.85 and line["top"] > page.height*.7:
                        line["kind"] = "footnote"
            blocks.extend(page_blocks(lines,
                                     page.page_number, len(blocks)))
            page.close()
    return blocks


# Layout residue that carries no wording: image placeholders, horizontal rules,
# bare page numbers ("3", "- 3 -", "Page 3 of 9").
_IMAGE_ONLY = re.compile(r"^(?:!\[[^\]]*\]\([^)]*\)\s*)+$")
_RULE = re.compile(r"^(?:-{3,}|\*{3,}|_{3,})$")
_PAGE_NUMBER = re.compile(r"^(?:page\s+)?[-–—]?\s*\d{1,4}\s*[-–—]?(?:\s+of\s+\d{1,4})?$", re.I)
# Emphasis and quote marks that may close a sentence after its punctuation.
_TRAILING_MARKS = "*_\"'”’) \t\n"
_SENTENCE_END = (".", "?", "!", ":")
# Endings that announce or continue an enumerated list.
_LIST_LEAD = (":", ";", "; and", "; or", ":-", "—")
# Endings that leave a clause open: the next text must continue it.
_CLAUSE_OPEN = (",", "(", "-", "–", "/")
_PROSE_KINDS = {"text", "page_markdown"}


def _is_residue(text):
    text = text.strip()
    return bool(_IMAGE_ONLY.match(text) or _RULE.match(text) or _PAGE_NUMBER.match(text))


def _running_lines(blocks):
    """Texts repeated at a page edge (first or last block) on several pages."""
    def key(text):
        return re.sub(r"\d+", "#", " ".join(text.split()).casefold())
    pages = {}
    for b in blocks:
        pages.setdefault(b["page"], []).append(b)
    seen = {}
    for number, page in pages.items():
        for edge in {id(page[0]): page[0], id(page[-1]): page[-1]}.values():
            seen.setdefault(key(edge["text"]), set()).add(number)
    return {k for k, found in seen.items() if len(found) > 1}, key


def _is_prose(block):
    text = block["text"].lstrip()
    return (block["kind"] in _PROSE_KINDS and "table" not in block
            and not text.startswith(("#", "<table", "|")))


def _mid_sentence(text):
    """Text opens with a lowercase word rather than a sentence or list item."""
    text = text.lstrip("*_\"'“‘ \t\n")
    return bool(re.match(r"[^\W\d_]", text) and text[0].islower()
                and not _ENUMERATOR.match(text))


_ENUMERATOR = re.compile(r"^(?:[a-z]{1,4}[.)]|\([a-z0-9]{1,5}\))\s", re.I)
# A numbered paragraph such as "77." or "76B." opens a new provision.
_PARAGRAPH_NUMBER = re.compile(r"^\d{1,3}[A-Z]{0,2}\.\s")


def _continues(previous, block):
    """True when block carries on a sentence that previous leaves unfinished.

    Within a page an unfinished block is enough. Across a page break, page
    furniture (footers, addresses) may also lack closing punctuation, so the
    next block must itself read as the middle of a sentence.
    """
    if not (_is_prose(previous) and _is_prose(block)):
        return False
    ending = previous["text"].rstrip(_TRAILING_MARKS)
    if _ENUMERATOR.match(block["text"].lstrip("*_\"'“‘ \t\n")) and ending.endswith(_LIST_LEAD):
        # A numbered item after a lead-in ("shall put in place:") or after the
        # previous item ("...;"), on the same or the next page: keep the list whole.
        return True
    if ending.endswith(_SENTENCE_END) or _PARAGRAPH_NUMBER.match(block["text"].lstrip("*_ \t\n")):
        return False
    last_page = (previous.get("segments") or [previous])[-1]["page"]
    if last_page == block["page"] or _mid_sentence(block["text"]):
        return True
    # "... provided under CICRA," + "2005, such disputes ...": an open clause carried
    # onto the next page, unless the next block opens a new numbered item.
    return (ending.endswith(_CLAUSE_OPEN)
            and not _ENUMERATOR.match(block["text"].lstrip("*_\"'“‘ \t\n")))


def clean(blocks):
    """Remove layout residue and rejoin sentences split by page or column breaks.

    Parsers emit image placeholders, rules, page numbers and running headers or
    footers as blocks, and split one sentence into several blocks at page breaks.
    Both mislead extraction: residue becomes targets, split sentences lose their
    subject or condition. Block refs are renumbered in document order. A block
    rejoined across pages keeps "segments": the offset where each page's text
    starts with that page's number and box, so citations name the right page.
    """
    content = [dict(b, bbox=dict(b["bbox"])) for b in blocks if not _is_residue(b["text"])]
    if not content:
        raise ValueError("No extractable text")
    running, key = _running_lines(content)
    kept = [b for b in content if key(b["text"]) not in running]
    merged = []
    for block in kept:
        if merged and _continues(merged[-1], block):
            previous = merged[-1]
            segments = previous.get("segments") or [
                {"start": 0, "page": previous["page"], "bbox": dict(previous["bbox"])}]
            joined = previous["text"].rstrip() + " "
            previous["text"] = joined + block["text"].lstrip()
            if segments[-1]["page"] == block["page"]:
                box, other = segments[-1]["bbox"], block["bbox"]
                box.update(l=min(box["l"], other["l"]), t=min(box["t"], other["t"]),
                           r=max(box["r"], other["r"]), b=max(box["b"], other["b"]))
                if len(segments) == 1:
                    previous["bbox"] = dict(box)
            else:
                segments.append({"start": len(joined), "page": block["page"], "bbox": dict(block["bbox"])})
            if len(segments) > 1:
                previous["segments"] = segments
            continue
        merged.append(block)
    if not merged:
        raise ValueError("No extractable text")
    for number, block in enumerate(merged):
        block["ref"] = f"#/texts/{number}"
    return merged


def parse(data):
    if len(data) > LIMIT or not data.startswith(b"%PDF-"):
        raise ValueError("Unsupported PDF")
    try:
        blocks = parse_ocria(data)
    except Exception:
        blocks = parse_pdfplumber(data)
    return clean(blocks)


app=FastAPI()
slot=asyncio.Lock()

@app.post("/parse")
async def parse_request(request:Request):
    if slot.locked():
        raise HTTPException(503)
    async with slot:
        data=bytearray()
        async for chunk in request.stream():
            if len(data)+len(chunk)>16*1024**2:
                raise HTTPException(413)
            data.extend(chunk)
        proc=await asyncio.create_subprocess_exec(sys.executable,"-m","agents.RIA_agent.document_parser",
            stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,start_new_session=True)
        try:
            output,_=await asyncio.wait_for(proc.communicate(data),timeout=160)
            if proc.returncode or len(output)>800000:
                raise HTTPException(422)
            return json.loads(output)
        finally:
            try:
                os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError:
                pass
            await proc.wait()


if __name__ == "__main__":
    json.dump(parse(sys.stdin.buffer.read(LIMIT + 1)), sys.stdout)
