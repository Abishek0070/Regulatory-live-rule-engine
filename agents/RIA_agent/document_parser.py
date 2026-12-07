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


def parse(data):
    if len(data) > LIMIT or not data.startswith(b"%PDF-"):
        raise ValueError("Unsupported PDF")
    try:
        return parse_ocria(data)
    except Exception:
        return parse_pdfplumber(data)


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
