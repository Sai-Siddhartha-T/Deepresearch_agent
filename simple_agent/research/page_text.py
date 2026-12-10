"""Bounded subprocess entry point for untrusted web-page parsing."""

import io
import json
import re
import sys

from bs4 import BeautifulSoup

_BLANK_LINES_RE = re.compile(r"\n{3,}")
_SPACES_RE = re.compile(r"[ \t]{2,}")


def _clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _SPACES_RE.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    return _BLANK_LINES_RE.sub("\n\n", text).strip()


def _html_to_text(html: str, url: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for node in soup(["script", "style", "noscript", "nav", "footer", "header", "aside"]):
        node.decompose()
    text = _clean_text(soup.get_text(separator="\n"))

    try:
        import trafilatura

        extracted = trafilatura.extract(
            html,
            url=url,
            include_comments=False,
            include_tables=True,
            favor_recall=True,
        )
        if extracted and len(extracted.strip()) > len(text):
            text = _clean_text(extracted)
    except Exception:  # noqa: BLE001 - extraction is best effort
        pass
    if text:
        return text
    try:
        import lxml.html

        document = lxml.html.fromstring(html)
        for node in document.xpath("//script|//style|//noscript|//nav|//footer"):
            node.drop_tree()
        return _clean_text(document.text_content())
    except Exception:  # noqa: BLE001
        return ""


def _pdf_to_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        pages = []
        for page in reader.pages[:40]:
            try:
                pages.append(page.extract_text() or "")
            except Exception:  # noqa: BLE001 - skip a broken page
                continue
        return _clean_text("\n".join(pages))
    except Exception:  # noqa: BLE001
        return ""


def _page_metadata(html: str) -> tuple[str, str | None]:
    soup = BeautifulSoup(html, "lxml")
    title = _clean_text(soup.title.get_text())[:300] if soup.title else ""
    tag = soup.select_one('meta[property="article:published_time"], meta[itemprop="datePublished"], time[itemprop="datePublished"]')
    raw = str(tag.get("content") or tag.get("datetime") or "") if tag else ""
    from datetime import date

    try:
        published = date.fromisoformat(raw[:10]).isoformat()
    except ValueError:
        published = None
    return title, published


if __name__ == "__main__":
    kind, encoding = sys.argv[1:3]
    body = sys.stdin.buffer.read()
    if kind == "pdf":
        text, title, published = _pdf_to_text(body), "", None
    else:
        try:
            html = body.decode(encoding, errors="replace")
        except LookupError:
            html = body.decode("utf-8", errors="replace")
        text = _html_to_text(html, "")
        title, published = _page_metadata(html)
    if len(text) > 4_000_000:
        sys.exit(2)
    sys.stdout.buffer.write(json.dumps([text, title, published]).encode("utf-8"))
