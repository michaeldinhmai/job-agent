"""The Help tab: docs/FAQ.md read into sections, questions and safe HTML.
Run: python tests/test_help.py
"""

from support import check, main  # noqa: E402 - also puts the repo on sys.path
from jobagent import help, webapp  # noqa: E402

SAMPLE = """# Title

Intro that isn't a question.

## Getting started

**How do I start?**
Open [Settings](#settings) and click **Save**.
1. First step
2. Second step
   continues here

- A `code` bullet

**Is <script> safe?**
Yes: <b>tags</b> are shown as text. [bad](javascript:alert(1)) [other](#nowhere)
[site](https://example.org/page?a=1&b=2)

## Empty section
"""


@check
def faq_markdown_becomes_sections_and_answers():
    sections = help.parse(SAMPLE)
    assert [(s["title"], s["id"], len(s["items"])) for s in sections] == [("Getting started", "getting-started", 2)]
    first, second = sections[0]["items"]
    assert first["q"] == "How do I start?"
    assert first["html"] == ('<p>Open <a href="#settings" data-tab="settings">Settings</a> and click <b>Save</b>.</p>'
                             "<ol><li>First step</li><li>Second step continues here</li></ol>"
                             "<ul><li>A <code>code</code> bullet</li></ul>"), first["html"]
    assert "Open Settings and click Save" in first["text"]


@check
def answers_are_escaped_and_only_safe_links_survive():
    item = help.parse(SAMPLE)[0]["items"][1]
    assert "<script>" not in item["html"] and "&lt;b&gt;tags&lt;/b&gt;" in item["html"], item["html"]
    assert "javascript:" not in item["html"] and "#nowhere" not in item["html"]
    assert 'href="https://example.org/page?a=1&amp;b=2" target="_blank" rel="noopener noreferrer"' in item["html"]


@check
def real_faq_is_served_and_every_question_has_an_answer():
    sections = webapp.app.test_client().get("/api/help").get_json()
    assert len(sections) >= 5, [s["title"] for s in sections]
    for s in sections:
        for item in s["items"]:
            assert item["q"].endswith(("?", ".")) and len(item["text"]) > 20, item["q"]
            assert "github.com/michaeldinhmai/job-agent/blob" not in item["html"]  # no "see the README on GitHub"


if __name__ == "__main__":
    main()
