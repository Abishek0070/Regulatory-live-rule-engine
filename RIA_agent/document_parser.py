import json
import re
import sys
from pathlib import Path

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


def parse(data):
    if len(data) > LIMIT or not data.startswith(b"%PDF-"):
        raise ValueError("Unsupported PDF")
    try:
        return parse_ocria(data)
    except Exception:
        if __package__:
            from .pdfplumber_parser import parse as fallback
        else:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from pdfplumber_parser import parse as fallback
        return fallback(data)


if __name__ == "__main__":
    json.dump(parse(sys.stdin.buffer.read(LIMIT + 1)), sys.stdout)
