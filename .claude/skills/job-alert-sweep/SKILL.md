---
name: job-alert-sweep
description: Sweep the user's inbox for job-alert emails (LinkedIn, Indeed, Glassdoor, ZipRecruiter), add the jobs in them to job-agent as listings, and move each imported alert to Trash so it isn't imported twice. Use when the user says "sweep my job alerts", "import my job alert emails", "check my email for jobs", or similar, inside the job-agent project.
---

# Job-alert sweep

Turns job-alert emails into job-agent listings. job-agent does the parsing;
your part is fetching the emails and tidying the inbox afterwards.

## Before you start

- Work from the job-agent project folder (the one with `start.py` and the
  `jobagent/` package).
- The project's environment must exist: `.venv/Scripts/python.exe` on
  Windows, `.venv/bin/python` on macOS/Linux. If it doesn't, tell the user to
  run the start script once (`start.bat`, `start.command` or `sh start.sh`)
  and stop.
- `config.json` must exist (the dashboard's Settings tab creates it). If
  it's missing, tell the user to open Settings and save, and stop.
- You need an email connector (Gmail, Outlook, or another mail tool that can
  search, read message bodies, and move a message to Trash). If none is
  connected, tell the user, and mention the no-connector alternative: the
  dashboard's **Import alert email** button takes saved .eml files.

## Steps

1. **Find alert emails** in the inbox from the last 14 days, unless the user
   gives another range. With Gmail, search:

   `in:inbox newer_than:14d from:(jobalerts-noreply@linkedin.com OR jobs-noreply@linkedin.com OR jobs-listings@linkedin.com OR indeed.com OR glassdoor.com OR ziprecruiter.com)`

   For other mail tools, search the same senders. If the user named other
   alert senders, include them.

2. **For each email, one at a time:**
   1. Read the message's **plain-text** body (with Gmail, the `PLAIN_TEXT`
      format). It has the same jobs as the HTML version at a fraction of the
      size. Only if the importer finds nothing in it (exit 2, below), read the
      HTML body and try once more with that.
   2. Save the body to a temporary file outside the project, for example in
      the system temp folder. The body can include sign-in links for the
      user's job-site accounts: don't print it, quote it, or keep the file
      afterwards.
   3. Run job-agent's importer on it:

      `<venv python> -m jobagent import-email --json <temp file>`

   4. Read the exit code and the JSON:
      - **Exit 0** (`found` is 1 or more): the jobs are in job-agent, including
        any it already had (`duplicates`). Move this email to **Trash**.
      - **Exit 2** (`found` is 0): job-agent didn't recognise any jobs in it,
        perhaps a newsletter or a layout it doesn't know. **Leave the email
        where it is** and note its subject for the report.
      - **Any other failure**: stop the sweep and show the user the error.
        Don't trash anything else.
   5. Delete the temporary file.

3. **Report** in a few lines: emails imported and moved to Trash, new
   listings added, listings that were already there, and the subjects of any
   emails left in the inbox because nothing was recognised. Suggest opening
   the dashboard (http://127.0.0.1:5151) to review the new listings.

## Rules

- Move imported emails to **Trash only**, never delete them permanently. The
  user can recover them from Trash for about 30 days.
- Never trash an email unless its import succeeded with `found` of 1 or
  more in this run.
- Never open, visit or fetch the job links, and never sign in to LinkedIn or
  any job site. job-agent works only from the email contents.
- Don't send, forward, reply to, or label emails, and don't touch anything
  that isn't one of the alert emails found in step 1.
- If the user asks to keep the emails, skip the Trash step and say so in
  the report.
