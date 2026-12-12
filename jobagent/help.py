"""The Help tab's questions and answers, read from docs/FAQ.md so the same
text works on GitHub and in the app.

FAQ.md's shape: "## Section" headings; each question a line of its own in
**bold**; answers are paragraphs, "- " bullet lists and "1. " numbered lists,
with **bold**, `code` and [links](https://...). A link to "#jobs",
"#pipeline", "#contacts" or "#settings" opens that tab of the dashboard.
"""

from __future__ import annotations

import html
import re

from .db import BUNDLE

FAQ_PATH = BUNDLE / "docs" / "FAQ.md"
TABS = ("jobs", "pipeline", "contacts", "settings", "help")


def _inline(text: str) -> str:
    out = html.escape(text, quote=True)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)

    def link(m):
        label, url = m.group(1), html.unescape(m.group(2))
        tab = url[1:] if url.startswith("#") else None
        if tab in TABS:
            return f'<a href="#{tab}" data-tab="{tab}">{label}</a>'
        if re.match(r"https://[\w.-]+(/[\w./%?=&#~+-]*)?$", url):
            return f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{label}</a>'
        return label
    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, out)


def _blocks(lines: list[str]) -> str:
    """Paragraphs and lists to HTML."""
    out, para, items, kind = [], [], [], None

    def flush():
        nonlocal para, items, kind
        if para:
            out.append(f"<p>{_inline(' '.join(para))}</p>")
        if items:
            out.append(f"<{kind}>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + f"</{kind}>")
        para, items, kind = [], [], None

    for line in lines:
        bullet = re.match(r"- (.*)", line)
        number = re.match(r"\d+\. (.*)", line)
        if not line.strip():
            flush()
        elif bullet or number:
            want = "ul" if bullet else "ol"
            if para or (kind and kind != want):
                flush()
            kind = want
            items.append((bullet or number).group(1))
        elif items and line.startswith("  "):
            items[-1] += " " + line.strip()
        else:
            if items:
                flush()
            para.append(line.strip())
    flush()
    return "".join(out)


def parse(text: str) -> list[dict]:
    """[{"title", "id", "items": [{"q", "html", "text"}]}] from FAQ.md text."""
    sections, lines, question = [], [], None

    def end_question():
        nonlocal lines, question
        if question and sections:
            body = _blocks(lines)
            plain = re.sub(r"<[^>]+>", " ", body)
            sections[-1]["items"].append({"q": question, "html": body,
                                          "text": " ".join(html.unescape(plain).split())})
        lines, question = [], None

    for line in text.splitlines():
        heading = re.match(r"## (.+)", line)
        ask = re.fullmatch(r"\*\*(.+)\*\*", line.strip())
        if heading:
            end_question()
            title = heading.group(1).strip()
            sections.append({"title": title, "id": re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-"),
                             "items": []})
        elif ask and sections:
            end_question()
            question = ask.group(1)
        elif question:
            lines.append(line)
    end_question()
    return [s for s in sections if s["items"]]


def load() -> list[dict]:
    return parse(FAQ_PATH.read_text(encoding="utf-8")) if FAQ_PATH.exists() else []
