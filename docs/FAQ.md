# Frequently asked questions

Short answers to what people usually ask. The [README](../README.md) has the
full detail.

## Getting started

**Do I need to know how to code?**
No. On Windows, download and run `job-agent-setup.exe` from the project's
[Releases page](https://github.com/michaeldinhmai/job-agent/releases/latest);
then open job-agent from the Start menu. On macOS and Linux, install Python
and double-click the start script. Everything else happens in your browser.
See the [Quickstart](../README.md#quickstart).

**Windows says it "protected your PC". Is the installer safe?**
That warning appears for any app that isn't signed with a paid certificate.
The installer is built automatically from this project's public code on
GitHub. Click **More info**, then **Run anyway**.

**Does it cost anything?**
job-agent is free and open source. The only optional cost is the AI summary
feature if you use your own API key, which the AI provider bills per use.
There's a free alternative, below.

**Which jobs and fields does it work for?**
Any field. You type the job titles and keywords you care about, and it
searches the companies and feeds you choose. It isn't tied to tech jobs.

**What happens the first time I open it?**
A short setup asks four questions: what job, where, which companies, and
your name and email (optional). Then job-agent fetches your first listings.
To go through it again later, open **Settings** and click **Use the quick
setup instead**.

**Why don't I see any listings?**
job-agent only reads the job boards you add under **Settings > Sources**.
Add a few companies with **Find a company's job board**, click **Save
settings**, then **Find new jobs** in the top bar.

**Where do I add my resume?**
**Settings > Profile > Resume file**: click **Choose File** and pick your
resume. It saves right away. job-agent keeps its own copy, and the Tailor,
Apply and AI features all work from it.

**Can I upload a PDF resume?**
Not yet. job-agent reads and tailors Word documents (.docx). In Word or
Google Docs, use **Save as / Download > .docx**.

**I uploaded a new version of my resume. Do I need to do anything else?**
No. The new upload replaces the old copy. If the new file can't be read,
job-agent tells you and keeps the old one.

## Finding and ranking jobs

**How does it decide which jobs rank highest?**
A matching title counts most, then location, then your keyword weights.
Click any listing to see exactly why it got its score. See
[How scoring works](../README.md#how-scoring-works).

**The ranking looks wrong. How do I fix it?**
Open a listing and read its explanation, then adjust your titles or keyword
weights in **Settings** and click **Re-rank jobs**. As you shortlist and ignore
listings, Settings also suggests keyword changes based on what you kept.

**Does it search LinkedIn or Indeed?**
No. It doesn't sign in to or scrape LinkedIn, because that breaks
LinkedIn's terms and could get your account restricted. It reads companies'
own job boards (Greenhouse, Lever, Ashby, Workday and others) plus a few
public feeds, which is where most of those postings come from anyway.

**How often does it look for new jobs?**
Whenever you click **Find new jobs** (or **Run daily check now**). You can also turn on the daily check in
the top bar (**Turn on**): it checks every morning at 8:00 while you're
logged in and writes a short report of new matches. The schedule is
Windows-only for now; on macOS or Linux, run `python -m jobagent digest`
from cron.

**A company I added stopped returning jobs.**
It has probably moved to a different job board. Search for it again with
**Find a company's job board** and replace the old entry. One broken source
never stops the others.

**I get job alerts by email. Can job-agent use them?**
Yes. In **Settings > Job-alert emails**, enter your email address and an app
password, then click **Check email now**. job-agent adds the jobs from
LinkedIn, Indeed, Glassdoor and ZipRecruiter alerts, and moves those emails
to Trash so they aren't added twice. It also checks every morning if the
daily schedule is on. Prefer not to connect your email? Save an alert email
and use **Import alert email** on the Jobs tab.

**What's an app password, and is it safe?**
It's a separate code your email provider creates for one app, so you never
give job-agent your real password. You need 2-step verification turned on
to create one ([Gmail](https://myaccount.google.com/apppasswords),
[Yahoo](https://login.yahoo.com/account/security/app-passwords)). job-agent
keeps it in your computer's password store and only reads job-alert emails,
plus replies from employers if you turn that on (see below).
You can delete the app password in your email account at any time, and
**Disconnect** in Settings removes it from your computer.

**Can it update my applications when an employer emails me?**
Yes, if you turn on **Look for replies from employers I applied to** in
**Settings > Job-alert emails**. When you check email, job-agent looks at the
sender and subject of recent emails for companies on your Pipeline, reads
only the ones that match, and spots interview invitations, rejections, offers
and "we received your application" emails. Each shows up under **Needs your
attention** with the sentence it's based on, for you to accept or dismiss.
Nothing changes until you click, nothing is sent anywhere, and those emails
are never moved or deleted.

**How do follow-up reminders work?**
An application that's been in applied or interviewing with no news for 14
days shows under **Needs your attention** and is flagged on the Pipeline.
Click **I followed up** once you have; adding a note or a next step also
restarts the clock. Change the number of days, or set it to 0 to turn
reminders off, in **Settings > Reminders**.

**What are the quick facts on a listing?**
Experience, degree, travel, clearance, visa sponsorship, days in the office
and job type, picked out of the posting's text. Click one to see the sentence
it came from. They're a shortcut, not a substitute for reading the posting.

**Does it work with Outlook or Hotmail?**
Not by connecting: Microsoft no longer lets apps sign in with a password.
Use **Import alert email** on the Jobs tab instead.

## Applying

**Does it apply to jobs for me?**
It fills in the application form for you, but you always review it and
click Submit yourself. Applications go out under your name, so job-agent
never sends one on its own. CAPTCHAs and legal attestation questions are
always left to you too.

**Which application forms can it fill?**
Greenhouse and Ashby work well. Workday and iCIMS need you to sign in to
each company's site first, and you'll fill in more by hand. Fields it isn't
sure about are marked `NEEDS YOU`.

**Does it make things up on my resume?**
Never. Tailored copies only reorder lines you wrote and swap in summary
sentences you approved in advance, and an automated test checks this on
every change. AI suggestions are shown for you to consider; they're never
written into your resume.

## AI features

**Do I need AI to use job-agent?**
No. Everything works without it. The **AI match & tailor resume** button
is optional and nothing is set up until you click it.

**I pay for Claude or ChatGPT. Can I use that?**
Yes, without an API key: click **Copy prompt** and paste it into a chat at
claude.ai or chatgpt.com. A subscription doesn't include an API key, so the
in-dashboard answer needs a separate pay-per-use developer key.

**Where is my API key stored?**
In your computer's own credential store (Windows Credential Manager, macOS
Keychain or the Linux keyring), never in a file. The dashboard only ever
shows its last four characters. To remove it, open any listing, click
**AI match & tailor resume**, then **Forget API key**.

**Can it tailor my resume for a job?**
Yes. Open the listing, click **AI match & tailor resume**, tick the suggested
rewordings you want (you can edit them), and click **Save tailored resume**.
You get a copy of your resume with only those lines changed; it's used when
you apply to that job and can be downloaded from the listing. Your original
resume never changes, and a change can't add a number that isn't on your
resume. Tailored copies are deleted after 30 days, except for jobs you
applied to.

**What else can AI do once a key is saved?**
- **Describe your search in a sentence.** The first-run setup (and **Use the
  quick setup instead** in Settings) shows a box where you write what you're
  looking for in your own words. **Fill in for me** suggests job titles,
  words to rank higher or lower, and locations. Check and edit them before
  saving; nothing is saved until you click **Save and find jobs**.
- **Suggest job titles from your resume.** Under the job titles (in setup and
  in Settings), **Suggest titles from my resume** lists 5 to 8 titles: close
  fits for what you already do, and realistic next steps. Each says why and
  quotes the line of your resume it's based on; a suggestion that cites
  something not on your resume is dropped. Tick the ones you want and click
  **Add selected titles**. Without an API key, the same button offers
  **Copy prompt**: paste it into claude.ai or chatgpt.com and add the titles
  you like yourself.
- **Read job emails job-agent doesn't recognise.** In **Settings > Job-alert
  emails**, tick **Use AI to read job emails job-agent doesn't recognise**.
  Alerts from other job sites and company newsletters then turn into
  listings too. Only jobs whose title appears in the email are added, and
  links are stripped of sign-in tokens. When a link only goes through an
  email-tracking service, job-agent saves a web search for the job instead
  of following it.

**What gets sent to the AI provider?**
Only what each feature needs, to whichever provider you chose, and only when
you use it: the job description and your resume text for **AI summary &
resume match**; your resume text for **Suggest titles from my resume**; the
sentence you wrote for **Fill in for me**; and, if you
ticked the email option, the alert emails job-agent couldn't read itself.
Emails from LinkedIn, Indeed, Glassdoor and ZipRecruiter are always read on
your computer.

## Applying

**Why do I have to reread the job description before applying?**
Applying to lots of similar roles makes it easy to send near-identical
applications and miss what a particular posting actually asks for. So
**Apply** shows the posting again and starts the pre-fill only after you've
scrolled through it and ticked the box. If you've applied to a similar
posting, the lines that only this one has are listed and highlighted.

## Privacy and your data

**Where is my data stored?**
On your computer: in `%LOCALAPPDATA%\job-agent` if you used the Windows
installer (paste that into File Explorer's address bar), otherwise in the
job-agent folder: `jobs.db` (listings and
history), `config.json` (search settings), `profile.json` (contact details),
and the `resume/` folder. These files are never uploaded or committed to
git.

**Does anything leave my computer?**
Only requests to the job boards you added, the application forms you
choose to fill, and, if you use them, your email provider (to read job
alerts and, if you turned it on, employer replies) and the AI provider. The dashboard only
accepts connections from your own computer.

**Does it store my passwords?**
Never your real passwords. For sites that need a sign-in (Workday, iCIMS)
you sign in yourself in a browser window, and only the session cookie is
kept. If you connect your email or add an AI key, that app password or key
is kept in your computer's password store, not in a file.

**How do I back up my job search?**
Copy `jobs.db`, `config.json`, `profile.json` and the `resume/` folder
somewhere safe.

## Updating and removing

**How do I update to a new version?**
Windows installer: download and run the new `job-agent-setup.exe`; your
settings and listings are kept. If you used `git clone`, run `git pull`. If you downloaded a ZIP, download
the new one, unzip it, and copy the files from the backup list above into
the new folder. Then run the start script; it installs anything new.

**How do I uninstall it?**
Turn off the daily schedule first if you turned it on (**Turn off** in the
top bar), and remove your API key if you saved one (see above). Then, if you used the
Windows installer, remove job-agent in **Settings > Apps**; otherwise delete
the job-agent folder. Your data stays in `%LOCALAPPDATA%\job-agent` (or the
job-agent folder) until you delete it.

**Something went wrong during setup.**
Run the start script again; it picks up where it left off. See
[Troubleshooting](../README.md#troubleshooting) for common problems.

**Where can I report a bug or ask something not covered here?**
Open an issue on the project's GitHub page.
