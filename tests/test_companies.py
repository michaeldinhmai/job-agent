"""Find companies hiring for your titles: AI or pasted names, each checked
for a job board, never suggesting companies the user avoids. No network:
the board lookup and the AI are stand-ins.
Run: python tests/test_companies.py
"""

import json

import httpx

from support import check, main  # noqa: E402 - also puts the repo on sys.path
from jobagent import companies, llm, sources, webapp  # noqa: E402

CONFIG = {"titles": {"include": ["support"]}, "companies": {"exclude": ["Fabrikam Inc."]},
          "locations": {"local_cities": ["Chicago"], "united_states_only": True},
          "sources": {"greenhouse": ["contoso"]}}
BOARDS = {  # company -> boards find_boards would return
    "Contoso": [{"ats": "greenhouse", "slug": "contoso", "jobs": 9, "matching": 2}],
    "Northwind": [{"ats": "lever", "slug": "northwind", "jobs": 3, "matching": 0},
                  {"ats": "ashby", "slug": "northwind", "jobs": 12, "matching": 4}],
    "Tailspin": [{"ats": "workable", "slug": "tailspin", "jobs": 5, "matching": 1}],
}


def patched(fn):
    def run():
        real = (sources.find_boards, webapp.cli.load_config, llm.load_settings, dict(llm._CALLERS))
        calls = []
        sources.find_boards = lambda name, client=None, titles=None: calls.append((name, titles)) or BOARDS.get(name, [])
        webapp.cli.load_config = lambda *a, **k: json.loads(json.dumps(CONFIG))
        try:
            fn(webapp.app.test_client(), calls)
        finally:
            sources.find_boards, webapp.cli.load_config, llm.load_settings = real[:3]
            llm._CALLERS.update(real[3])
    run.__name__ = fn.__name__
    return run


@check
def pasted_names_are_cleaned():
    assert companies.clean_names("1. Contoso — big team\n- **Northwind**\n* Contoso, Inc.\n\nTailspin - remote\n") == \
        ["Contoso", "Northwind", "Tailspin"]
    assert len(companies.clean_names([f"Co {i}" for i in range(200)])) == companies.MAX_NAMES
    assert companies.clean_names(None) == [] and companies.clean_names("  \n ") == []


@check
@patched
def checking_skips_avoided_known_and_boardless_companies(client, calls):
    r = client.post("/api/companies/check", json={"names": "Fabrikam\nContoso\nNorthwind\nTailspin\nNowhere Co"}).get_json()
    assert [c["name"] for c in r["companies"]] == ["Northwind", "Tailspin"], r
    assert r["companies"][0]["ats"] == "ashby" and r["companies"][0]["matching"] == 4  # best board wins
    assert (r["avoided"], r["already"], r["not_found"]) == (["Fabrikam"], ["Contoso"], ["Nowhere Co"]), r
    assert "Fabrikam" not in [n for n, _ in calls]  # avoided companies aren't even looked up
    assert all(t == ["support"] for _, t in calls)
    assert client.post("/api/companies/check", json={"names": ""}).status_code == 400


@check
@patched
def the_search_being_edited_overrides_saved_settings(client, calls):
    r = client.post("/api/companies/check", json={"names": ["Northwind"],
                                                 "search": {"titles": ["analyst"], "avoid": ["Northwind"]}}).get_json()
    assert r["avoided"] == ["Northwind"] and calls == [], r
    r = client.post("/api/companies/check", json={"names": ["Tailspin"], "search": {"titles": []}})
    assert r.status_code == 400 and "job titles" in r.get_json()["error"]


@check
@patched
def ai_suggestions_are_checked_and_never_include_avoided_companies(client, calls):
    llm.load_settings = lambda: None
    r = client.post("/api/companies/suggest", json={})
    assert r.status_code == 400 and r.get_json()["needs_key"]

    prompts = []
    llm.load_settings = lambda: {"provider": "anthropic", "api_key": "k", "model": "m"}
    llm._CALLERS["anthropic"] = lambda key, model, prompt, schema, name: prompts.append(prompt) or json.dumps(
        {"companies": [{"name": "Fabrikam", "why": "avoid me"}, {"name": "Tailspin Inc.", "why": "hires remote"},
                       {"name": "Northwind", "why": "big support team"}]})
    r = client.post("/api/companies/suggest", json={}).get_json()
    assert [(c["name"], c["why"]) for c in r["companies"]] == [("Northwind", "big support team")], r
    assert r["avoided"] == ["Fabrikam"] and r["not_found"] == ["Tailspin Inc."]
    assert "Fabrikam Inc." in prompts[0] and "<job_titles>\nsupport\n</job_titles>" in prompts[0]
    assert "Chicago" in prompts[0] and "United States only" in prompts[0]

    chat = client.post("/api/companies/prompt", json={}).get_json()["prompt"]
    assert "one company name per line" in chat


@check
def board_lookup_counts_openings_matching_titles():
    def handler(request):
        if request.url.host == "boards-api.greenhouse.io" and "/boards/acme/" in request.url.path:
            return httpx.Response(200, json={"jobs": [{"title": "Customer Support Lead"}, {"title": "Engineer"},
                                                      {"title": "Support Operations Analyst"}]})
        return httpx.Response(404)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        boards = sources.find_boards("Acme", client=client, titles=["support"])
    assert boards == [{"ats": "greenhouse", "slug": "acme", "jobs": 3, "matching": 2}], boards


if __name__ == "__main__":
    main()
