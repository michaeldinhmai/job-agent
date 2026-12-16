# job-agent

[![CI](https://github.com/michaeldinhmai/job-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/michaeldinhmai/job-agent/actions/workflows/ci.yml)
[![CodeQL](https://github.com/michaeldinhmai/job-agent/actions/workflows/codeql.yml/badge.svg)](https://github.com/michaeldinhmai/job-agent/actions/workflows/codeql.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**A local job-search assistant: it finds listings across a dozen job boards,
ranks them against what you're looking for, tracks your applications, and
pre-fills the forms. You review and submit every application yourself.**

It works for any field. You tell it the titles, keywords, locations and
companies you care about, and it pulls listings from eight applicant-tracking
systems (Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Recruitee,
Workable, Comeet) plus RSS feeds, RemoteOK and Himalayas. Each listing is
normalized into one shape (title, company, location, remote, salary, posted
date, apply link), scored with an explanation, and shown in a local
dashboard.

Everything runs on your computer. Your search settings, contact details,
resume and job history stay in local files that are never committed.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/dashboard-dark.png">
  <img alt="job-agent dashboard: ranked listings with match score, company, location, parsed salary, status and source job board" src="docs/dashboard-light.png">
</picture>

*Screenshots use fictional demo data.*

Questions? Open the **Help** tab in the dashboard, or read the [FAQ](docs/FAQ.md).

## Quickstart

**Windows, easiest:** download `job-agent-setup.exe` from the
[latest release](https://github.com/michaeldinhmai/job-agent/releases/latest)
and run it. Nothing else to install. Windows may say it "protected your PC"
because the installer isn't signed: click **More info**, then **Run anyway**.
job-agent then opens from the Start menu or the desktop shortcut, and your
settings and listings are kept in `%LOCALAPPDATA%\job-agent`.

**macOS, Linux, or running from source on Windows:** you need [Python 3.11 or newer](https://www.python.org/downloads/). On
Windows, tick **Add python.exe to PATH** when installing it.

1. Download job-agent: the green **Code** button on GitHub, then
   **Download ZIP**, and unzip it anywhere. (Or `git clone` it.)
2. Start it:
   - **Windows:** double-click `start.bat`.
   - **macOS:** double-click `start.command`. If macOS says it can't be
     opened, right-click it and choose **Open**, or run `sh start.command` in
     Terminal.
   - **Linux:** run `sh start.sh`.

The first start sets everything up in a private `.venv` folder inside
job-agent (a few minutes, including a one-time browser download used to
pre-fill applications), then opens the dashboard in your browser. Later
starts take seconds. Keep the window that opens; closing it stops job-agent.

<details>
<summary>Manual setup, if you prefer</summary>

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium       # only needed for pre-filling applications
python run_ui.py
```

</details>

The dashboard runs at <http://127.0.0.1:5151>. On the first run a short
setup asks four questions: the job titles you want, where (US-only, and
optionally your city), which companies (type a name and job-agent finds its
job board), and your name and email for pre-filling applications. Then it
fetches your first listings. With an AI key saved, the first step also lets
you describe the job you want in a sentence and fills in the answers for you
to check, and **Suggest titles from my resume** lists titles that fit your
resume, each with the resume line it's based on (without a key, it gives you
a prompt to paste into claude.ai or chatgpt.com). You can skip the setup and use the **Settings** tab, which has
every option:

1. **Search:** enter the job titles you want (one per line). Optionally add
   keyword weights, words that should reject a listing, and companies to hide.
2. **Location:** US-only or not, whether to keep listings with no location,
   optional local cities (only remote jobs or jobs in those cities are kept), and
   your state (remote jobs open only in certain states are kept when yours is one).
3. **Sources:** type a company name into **Find a company's job board** and
   click **Add** on what it finds, or let **Find companies hiring for your
   titles** suggest a wide range of companies (see below). You can also paste
   board names directly. RemoteOK is one checkbox away if you want a broad feed.
4. **Profile** and **Application answers:** your name, email, phone, LinkedIn
   and standard yes/no answers, used to pre-fill forms. Under **Resume file**,
   upload your resume (.docx). job-agent keeps a copy in its `resume/` folder
   (never committed), and Tailor, Apply and AI match all work from it. You can
   type the path to a .docx elsewhere on your computer instead.
5. Click **Save settings**, then **Find new jobs** in the top bar to pull your first
   listings.

You can come back to Settings any time. When you change search rules, click
**Re-rank jobs** to re-rank listings you already have.

## Using the dashboard

| Tab | What it's for |
|---|---|
| **Jobs** | Every listing, ranked. Filter by status, company, state, source, minimum score or search text. Change a status inline, click a row for full detail, add a listing by hand, export to CSV. |
| **Pipeline** | A board of everything you're pursuing: shortlist, applied, interviewing, offer, rejected. Drag a card to move it. Applied or interviewing jobs with no news for 14 days (change it in **Settings > Reminders**) are flagged **Follow up**. Below the board, **How far your applications get** shows interview and offer rates by source and by match score. |
| **Contacts** | People you've reached out to: company, channel, date, outcome and follow-up notes, optionally linked to a listing. |
| **Settings** | Your search rules, sources, profile and application answers (see Quickstart). |

The dashboard works on phones and tablets too: tables turn into cards and
job details open full screen.

### Needs your attention

A panel above the tabs lists what's waiting on you:

- **Replies from employers:** if you turn on **Look for replies from
  employers I applied to** in **Settings > Job-alert emails**, Check email
  also looks for interview invitations, rejections, offers and application
  confirmations from companies on your Pipeline. Each one shows the sentence
  it's based on; click **Move to interviewing** (or whichever status) to
  accept, or **Not right** to dismiss. Nothing moves on its own, and those
  emails are never moved or deleted.
- **Time to follow up:** applications with no news for the reminder period.
  Click **I followed up** to note it and restart the clock. Adding any note
  or setting a next step does the same.

The daily summary lists both too.

### Quick facts

Each listing shows facts picked out of the posting's text: years of
experience, degree, travel, clearance, visa sponsorship, days in the office
and job type. Click a fact to see the sentence it came from.

<img alt="Pipeline board with shortlist, applied, interviewing, offer and rejected columns; one applied card is flagged for a follow-up" src="docs/pipeline.png">

### Notes and next steps

Open any listing to keep track of it:

- **Next step:** what's coming and when, e.g. "Phone screen" on Thursday.
  The Pipeline card shows it, marked **Coming up** within two days and
  **Today** or **Overdue** in red.
- **Notes & history:** add notes as things happen (who you talked to, what
  they said). Status changes are recorded automatically, so you can see when
  you applied and when you got the interview. Notes can be deleted; the
  status history can't.

### Job-alert emails

If you get job alerts by email from LinkedIn, Indeed, Glassdoor or
ZipRecruiter, job-agent can turn them into listings. It never signs in to
those sites; it reads only the emails you already receive.

- **Connect your email (easiest):** in **Settings > Job-alert emails**, enter
  your email address and an *app password*, a separate code you create in
  your email account's security settings (Gmail, Yahoo, iCloud and AOL
  support them; Outlook.com and Hotmail no longer do). Then click **Check
  email now**, or leave it to the daily schedule. Jobs are added and the
  alert emails they came from move to Trash, unless you untick that option.
  The app password is kept in your computer's password store, and you can
  delete it in your email account at any time.
- **With Claude Code:** open the job-agent folder in Claude Code and say
  *"sweep my job alerts"*. The project's **job-alert-sweep** skill
  (`.claude/skills/job-alert-sweep/`) uses your email connector (Gmail,
  Outlook, ...) to find alert emails from the last two weeks, adds their jobs,
  and moves each imported email to Trash so it isn't imported again. Emails
  it can't read jobs from stay in your inbox. Trash keeps them for about 30
  days if you need one back.
- **Without Claude:** click **Import alert email** on the Jobs tab and choose
  saved email files (Gmail: **⋮ → Download message**), or paste an email's
  source (**⋮ → Show original**).
- **From the command line:** `python -m jobagent import-email alert.eml`.

With an AI key saved (see Resume tools), you can also tick **Use AI to read
job emails job-agent doesn't recognise** in Settings: alerts from other job
sites and company newsletters become listings too. Only those emails are sent
to the AI provider, and only jobs whose title appears in the email are added.

Alerts include a title, company, location and link but no job description,
so these listings are scored on title and location only. Links in alert
emails can carry a sign-in token for your account on the job site; job-agent
strips links down to the bare job address before saving them.

### It learns from how you triage

As you shortlist, apply to and ignore listings, the **Keyword weights** box
in Settings starts suggesting changes, for example demoting a word that only
ever shows up in listings you ignored, or boosting one that keeps appearing in
the ones you kept. Click **Apply** to add a suggestion to the form, then
**Save**. Nothing changes until you save. Employer rejections don't count as
feedback; only what *you* ignore does.

### Finding job boards

Most companies post jobs through an applicant-tracking system, and job-agent
reads each company's board directly. **Find a company's job board** checks
Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee, Workable and iCIMS for a
board matching the name you type and lists the ones with open jobs. iCIMS
portals are searched once per job title, like Workday sites. To add a
Workday site, take it from the careers page address:
`acme.wd5.myworkdayjobs.com/AcmeCareers` goes under **Workday sites** as
`acme.wd5/AcmeCareers`. Each Workday site is searched once per job title.
Workday limits automated requests, so keep that list short; for large
employers, job-alert emails (**Check email**) work better. Comeet companies need a few
details from their careers page instead; see the comments in
[config.example.json](config.example.json).

**Find companies hiring for your titles** (in Settings under Sources, and in
the first-run setup) casts a wide net for you:

- **Find companies for me** (with an AI key) asks for 40 to 50 companies of
  every size and industry that hire for your job titles in your location.
- **Paste a list of companies** checks names you paste, one per line. No key?
  **Copy a prompt**, ask claude.ai or chatgpt.com, and paste its answer back.

Each company is then looked up on the job systems above, so only companies
with a real board and open jobs are shown, with how many openings match your
titles right now; those are ticked for you. Companies under **Companies to
hide** are never suggested or looked up, and boards you already have are
skipped. Nothing is added until you click **Add selected companies** and save.

<img alt="Settings tab on first run: welcome banner and the Search section with target titles, excluded titles and keyword weights" src="docs/settings.png">

## Use it from Claude (MCP)

job-agent can also be used from Claude Desktop, Claude Code or any other app
that supports MCP (Model Context Protocol, a standard way for AI apps to use
local tools). Ask in plain words, for example:

- "What new jobs match me today? Show the top five."
- "What's waiting on me?" (employer replies, follow-ups, next steps)
- "Shortlist job 42 and add a note that I emailed the recruiter."
- "Find 40 companies of every size hiring support leads near me and add the
  ones with matching openings."

It changes nothing about the dashboard. The MCP server is a small program on
your computer that your AI app starts when it needs it, reading and writing
the same jobs, settings and data folder as the dashboard. Use both side by
side; nothing is uploaded or hosted anywhere. Your AI app does send the parts
of your job search it reads (job titles, descriptions, notes) to its AI
provider, as with anything you share in a chat.

**Set it up (no coding):**

1. Install [Claude Desktop](https://claude.ai/download) and open it once.
2. Open job-agent, go to **Settings**, and under **Use job-agent from Claude**
   click **Add to Claude Desktop**.
3. Quit Claude Desktop completely (on Windows, also from the icon by the
   clock) and open it again. **Settings > Developer** in Claude Desktop should
   now list job-agent as running.

**Claude Code:** copy the command shown under **Use job-agent from Claude**,
or run `python -m jobagent mcp-setup` to print it. It looks like:

```bash
claude mcp add --scope user -e PYTHONPATH=/path/to/job-agent job-agent -- /path/to/job-agent/.venv/bin/python -m jobagent mcp
```

**Other MCP apps, or by hand:** the same place shows the JSON to add to your
app's MCP settings (in Claude Desktop: **Settings > Developer > Edit Config**).
From source it runs `<job-agent>/.venv/.../python -m jobagent mcp` with
`PYTHONPATH` set to the job-agent folder; the Windows installer's version
runs `job-agent.exe mcp`. `python -m jobagent mcp-setup
--add-to-claude-desktop` does step 2 from a terminal, keeping a `.bak` copy
of Claude Desktop's settings.

**What Claude can do:** search and read your saved jobs (with quick facts and
history), see what's waiting on you and your pipeline, read your search
settings, change a job's status, add notes and next steps, accept or dismiss
status updates from employer emails, add a job by hand, find new jobs, check
your job-alert email, and look up and add company job boards (skipping
companies you hide). Your app asks you before a tool runs, unless you allow
it.

**What it can't do, on purpose:** apply to jobs, delete anything, change
your email or AI key settings, or see any password. Those stay in the
dashboard.

## Applying

Pick a listing and let job-agent fill in the form. In the dashboard, **Apply**
first shows the job description again: scroll through it and tick **I've
reread this posting** to start. If you've applied to a similar posting before,
it points out the lines only this one has (highlighted in the description), so
near-identical applications don't miss what this role asks for. The reread is
noted in the listing's history.

From the command line:

```bash
python -m jobagent apply 42           # one listing (id from the dashboard or `list`)
python -m jobagent queue 42 57 63     # several, one after another in one browser window
```

A real browser window opens with the form pre-filled from your profile and,
if you set it up, a resume tailored to that listing. Fields it couldn't fill
confidently are reported as `NEEDS YOU`. You finish those, pass any CAPTCHA,
and click Submit yourself. When the confirmation page appears, the listing is
marked `applied` automatically.

| Job board | Sign-in needed | Status |
|---|---|---|
| Greenhouse | no | works |
| Ashby | no | works |
| Workday | your account per company | parked |
| iCIMS | your account per company | experimental: expect to fill more yourself |

For Workday and iCIMS, run `python -m jobagent.workday login <url>` (or
`jobagent.icims`). A browser opens, **you** sign in, close the window, and only
the session cookie is saved, in the git-ignored `auth/` folder.

## Daily automation

Turn on the daily check from the dashboard's top bar (**Turn on** next to "Daily check"), or with
`python -m jobagent schedule on`. Every morning at 8:00 it runs `digest`,
which:

1. ingests all your sources,
2. tailors a resume for each new match (if `variants.json` is set up),
3. writes `reports/digest-YYYY-MM-DD.md` listing the new matches with
   ready-to-run `apply` commands.

The schedule uses Windows Task Scheduler (`digest.bat`). On macOS or Linux,
run `python -m jobagent digest` from cron instead.

## Resume tools

- **Gap report:** the **Tailor** button on a listing (or
  `python -m jobagent tailor <id>`) compares the job description with your
  resume and shows which of its terms your resume already demonstrates and
  which it doesn't. It's a reading aid for rewording real experience, not a
  keyword stuffer.
- **Auto-tailored copies:** copy `variants.example.json` to `variants.json`
  and describe your resume's competency lines plus any alternative summary
  sentences you approve. For each listing, job-agent picks the closest
  domain, reorders your competency lines to lead with what that posting cares
  about, and optionally swaps in your approved summary sentence. The result is
  saved as `resume/tailored/<id>_<company>.docx` and attached when you apply.
  **It never writes new wording.** Every word comes from your base resume or
  a sentence you approved, and a test enforces that. Tailored copies are
  deleted after 30 days, except the ones you applied with.
- **AI match & tailor resume (optional):** the **AI match & tailor resume**
  button on a listing summarizes the posting, lists its must-haves and
  nice-to-haves, suggests rewordings of lines on your resume that match it,
  and names the gaps to prepare for. Nothing is set up until you click it.
  To tailor, tick the rewordings you want (edit them first if you like) and
  click **Save tailored resume**: job-agent saves a copy of your resume with
  only those lines changed, attaches it when you apply to that job, and lets
  you download it from the listing. Your original resume never changes. Only
  lines that are on your resume can change, and a change can't add a number
  your resume doesn't have.
  - *With an API key* (Claude or OpenAI): paste it when asked and the answer
    appears in the dashboard. A Claude or ChatGPT **subscription doesn't
    include an API key**; keys come from a separate pay-per-use developer
    account ([Claude](https://console.anthropic.com/settings/keys),
    [OpenAI](https://platform.openai.com/api-keys)). The key is kept in
    your computer's credential store (Windows Credential Manager, macOS
    Keychain, or the Linux keyring), never in a file, and the dashboard only
    ever shows its last four characters. If you'd rather not save it, set
    `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` before starting job-agent. Your resume and the job description are
    sent to the provider you pick.
  - *Without a key:* click **Copy prompt** and paste it into a chat at
    claude.ai or chatgpt.com. This works with a normal subscription.
  - Suggestions are shown, never written to your resume. A suggested rewrite
    is kept only if it starts from a line that's really on your resume, and
    any number it introduces that your resume doesn't contain is flagged so
    you can check it.

## Command line

Everything in the dashboard is also available as `python -m jobagent <command>`:

| Command | What it does |
|---|---|
| `ingest [--source X]` | Fetch listings from your sources |
| `digest` | Ingest, tailor new matches, write the daily report |
| `schedule on\|off\|status` | Turn the 8:00 daily digest on or off, or check it |
| `list [--min-score N] [--status S]` | Ranked listings, each with a `why:` line explaining the score |
| `show <id>` / `open <id>` | Full detail / open the posting in your browser |
| `apply <id-or-url>` / `queue <ids...>` | Pre-fill one or several applications |
| `mark <id> <status>` | new, shortlist, applied, interviewing, offer, ignored, rejected |
| `tailor <id>` | Resume gap report for one listing |
| `rescore` | Re-apply your search rules without re-fetching |
| `import-email FILE...` | Add listings from job-alert emails (.eml, .html, .txt, or `-` for stdin) |
| `export [--out f.csv]` | Export listings to CSV |
| `find-hm <id>` / `set-hm <id> <name>` | Build search queries for finding the hiring manager / record who it is |
| `delete <id>` | Permanently delete a listing (`-y` skips the prompt) |
| `contact add\|list\|show\|update\|delete` | Manage networking contacts |
| `mcp` | Run the MCP server (your AI app starts this; see [Use it from Claude](#use-it-from-claude-mcp)) |
| `mcp-setup [--add-to-claude-desktop]` | Show the MCP settings for this install, or add them to Claude Desktop |
| `directory [status\|refresh\|sweep]` | Show the company list (companies known on each job site), rebuild it from Common Crawl, or search every company on it and save the ones hiring for your titles |

Resume tailoring directly: `python -m jobagent.autotailor generate <id> | batch | purge`.

## Configuration files

The Settings tab writes these for you. They live in the project folder and
are git-ignored, so your copies never get committed:

- **config.json**: search rules and sources. Settings covers the common
  fields. A few advanced ones are edited in the file, with comments in
  [config.example.json](config.example.json) explaining each: Workday,
  Comeet and RSS sources, the Himalayas and Torre feeds, a second title tier
  that needs a technical keyword to count, `role_families` (department
  keywords for `find-hm`) and `resume_analysis.vocab` (terms the gap report
  always flags). Saving from Settings leaves these advanced fields untouched.
- **profile.json**: contact details and standard application answers.
  **Never passwords.**
- **variants.json**: approved building blocks for tailored resumes (see
  Resume tools). Edited by hand.
- **llm.json**: which AI provider and model you chose for AI summary &
  resume match. The API key itself is in your computer's credential store;
  click **Forget API key** to remove both.

### How scoring works

A title match is worth +10 and a location match +3. Each keyword weight
applies in full when the word is in the title; a keyword in the description
adds +1, capped at +4 total so keyword-stuffed postings can't dominate.
Negative weights demote without rejecting. Matching is whole-word, so "intern"
doesn't reject "International". Rejected listings say why (`excluded title:`,
`not US:`, ...), and listings you've shortlisted or applied to are never hidden
by the score filter.

## Safety design

These are deliberate choices, not missing features:

- **No auto-submit.** Applications go out under your real name, so you read
  and submit every one. The submit click, CAPTCHAs and attestation questions
  always stay manual.
- **No stored passwords.** Only browser session cookies, git-ignored. The
  optional email app password and AI key go in your computer's password
  store, never in a file.
- **No invented resume content.** Tailoring only rearranges what you wrote
  and approved.
- **No LinkedIn automation.** It breaks LinkedIn's terms and risks your
  account. Sources are public job-board APIs and feeds only.
- **Local only.** The dashboard listens on 127.0.0.1, rejects cross-site
  requests that change data, and your data never leaves your computer except
  as requests to the job boards themselves. The optional MCP server talks only
  to the AI app on your computer that starts it, over stdin/stdout, and has
  no tools to apply, delete or change credentials.

## Development

```bash
python tests/run_all.py            # everything
python tests/run_all.py llm alerts # only files whose name matches
python tests/test_webapp.py        # one file, with a line per check
```

Tests live in `tests/`, one plain script per area (`test_sources.py` for the
job-board adapters, `test_security.py` for CSRF and SQL injection, and so
on), with recorded responses and sample emails in `tests/fixtures/`. There's
no test framework: a check is a function marked `@check` (from
`tests/support.py`) that uses `assert`.

The tests use temporary databases, fixture configs and recorded API
responses. They never touch your `jobs.db` or config files and need no
network. CI runs all of them on every push, plus CodeQL and a dependency
audit.

```
jobagent/
  webapp.py      dashboard API + settings      static/      dashboard UI
  cli.py         commands                      db.py        SQLite storage
  sources.py     job-board fetchers + finder   matcher.py   scoring + suggestions
  locations.py   location parsing              salary.py    salary parsing
  resume.py      gap report                    autotailor.py tailored resumes
  applyflow.py   shared form-filling           greenhouse.py ashby.py workday.py icims.py
config.example.json  profile.example.json  variants.example.json   templates
test_*.py  tests/fixtures/                                          tests
```

## Troubleshooting

More answers in the [FAQ](docs/FAQ.md).

- **`ModuleNotFoundError: No module named 'flask'`**: you're running a
  Python outside the project's environment. Use the start script, or run
  `.venv\Scripts\python run_ui.py`.
- **Setup stopped partway:** run the start script again; it picks up where it
  left off. To start completely fresh, delete the `.venv` folder first. Your
  settings and listings are kept.
- **Port 5151 is in use:** job-agent is probably already running in another
  window; the start script just opens it in your browser.
- **A source fails during ingest**: the company probably moved to a different
  job board. Use **Find a company's job board** again and replace the old
  entry. One failing source never stops the others.
- **The ranking looks wrong**: open the listing and read why it scored the
  way it did, adjust your keyword weights in Settings, then **Re-rank jobs**.
- **A form field isn't filled**: run `apply` with
  `--headless --screenshot s.png` to see what happened without opening a
  window.
- **The schedule didn't run**: it only runs while you're logged in to
  Windows; check with `python -m jobagent schedule status` and
  `logs/digest.log`.

## License

[MIT](LICENSE). Use it, fork it, change it.
