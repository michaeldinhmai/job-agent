# Help and common questions

Quick answers about using job-agent. In the app, open the **Help** tab to
search them.

## Getting started

**Do I need to know how to code?**
No. Everything happens in your web browser.
- **Windows:** download `job-agent-setup.exe` from the
  [Releases page](https://github.com/michaeldinhmai/job-agent/releases/latest),
  run it, then open job-agent from the Start menu.
- **Mac or Linux:** install Python, then double-click the start script.

**Windows says it "protected your PC". Is the installer safe?**
That warning shows for any app that isn't signed with a paid certificate. The
installer is built automatically from job-agent's public code. Click
**More info**, then **Run anyway**.

**Does it cost anything?**
No, job-agent is free. The only optional cost is AI with your own API key,
which the AI provider bills per use. Every AI feature also has a free
**Copy prompt** option.

**Does it work for my field?**
Yes, any field. You choose the job titles and keywords, and the companies to
search.

**What happens the first time I open it?**
A short setup asks four things: the job you want, where, which companies, and
your name and email (optional). Then it finds your first jobs. To go through
it again, open [Settings](#settings) and click **Use the quick setup
instead**.

**Why don't I see any jobs?**
job-agent only searches the companies you add. The top of **Sources** in
[Settings](#settings) says what it's searching, for example "Searching 12
companies on 3 job sites", and turns orange when nothing is.
1. Open [Settings](#settings) and go to **Sources**. Each job site
   (Greenhouse, Lever, Ashby and others) has an on/off switch. A site that's
   on but has no companies searches nothing, and says so under its switch.
2. Click **Find companies for me** (or paste a list of companies) under
   **Find companies hiring for your titles**, or look up one company with
   **Find a company's job board**.
3. Click **Save settings**, then **Find new jobs** at the top.

## Finding jobs

**How does it rank jobs?**
A matching job title counts most, then location, then your keywords. Click
any job to see why it got its score.

**Why was a remote job left out?**
Some remote jobs are open only in certain states, such as "Remote - OH;
Remote - PA". Set **Your state** in [Settings](#settings) under **Location**
and those jobs are kept when your state is listed. Without it, they're kept
wherever they are.

**The ranking looks wrong. How do I fix it?**
1. Click a job and read **Why it matched**.
2. In [Settings](#settings), change your job titles or keyword weights.
3. Click **Re-rank jobs** at the top.

As you shortlist and ignore jobs, Settings also suggests keyword changes.

**Does it search LinkedIn or Indeed?**
Not directly: signing in to LinkedIn with a robot breaks its rules and could
get your account restricted. job-agent searches companies' own job pages,
where most of those postings come from anyway. You can still use your
LinkedIn and Indeed alert emails (see **Job-alert emails** below).

**How often does it look for new jobs?**
Whenever you click **Find new jobs**. Click **Turn on** next to **Daily
check** at the top and it also checks every morning at 8:00 while you're
signed in to your computer (Windows only for now).

**How do I find more companies to search?**
Use **Find companies hiring for your titles** in [Settings](#settings) under
**Sources** (it's also in the first-run setup).
- **Find companies for me** suggests 40 to 50 companies of every size and
  industry that hire for your titles (needs an AI key).
- **Paste a list of companies**, one per line. No AI key? Click **Copy a
  prompt**, ask Claude or ChatGPT, and paste its answer.

job-agent checks each company's job page and ticks the ones with jobs
matching your titles right now. Tick or untick, click **Add selected
companies**, then **Save settings**.

**How do I find companies without adding them one by one?**
Save your job titles, then click **Search all companies** at the top of
**Sources** in [Settings](#settings), or above your job list. job-agent
checks every company on its company list for open jobs whose title matches
yours, in any location, and adds the ones hiring to the job sites below it.
Your daily check then looks at those companies every day, so new jobs there
show up right away. It takes 2 to 3 minutes in the background. Once a month
is plenty; job-agent reminds you when it has been longer than that.

**What is the company list?**
No job site publishes the companies that use it, so job-agent comes with its
own list: thousands of companies on Greenhouse, Lever, Ashby,
SmartRecruiters, Recruitee, Workable and iCIMS, gathered from Common Crawl, a
free public archive of the web. iCIMS is common among mid-size and large
employers. To get a newer one, open **About the company
list** at the top of **Sources** in [Settings](#settings) and click **Update
company list**. It takes about an hour in the background, so you can keep
working.

**Can I keep certain companies out?**
Yes. List them under **Companies to hide** in [Settings](#settings). Their
jobs are hidden, and they're never suggested when you look for companies.

**A company I added stopped showing jobs.**
It has probably moved to a different job page. Search for it again with
**Find a company's job board** and replace the old entry. One broken company
never stops the others.

**What are the quick facts on a job?**
Experience, degree, travel, clearance, visa sponsorship, days in the office
and job type, picked out of the posting. Click one to see the sentence it came
from. Always check the posting itself before applying.

## Job-alert emails

**Can job-agent use my job-alert emails?**
Yes, from LinkedIn, Indeed, Glassdoor and ZipRecruiter.
1. Open [Settings](#settings) and go to **Job-alert emails**.
2. Enter your email address and an app password (see the next question).
3. Click **Check email now**, or use **Check email** at the top any time.

The jobs are added and those alert emails move to Trash so they aren't added
twice (you can turn that off). Don't want to connect your email? Save an alert
email and use **Import alert email** on the [Jobs](#jobs) tab.

**What's an app password, and is it safe?**
It's a separate code your email provider makes for one app, so job-agent
never has your real password. Create one in your email account's security
settings ([Gmail](https://myaccount.google.com/apppasswords),
[Yahoo](https://login.yahoo.com/account/security/app-passwords)); you need
2-step verification turned on. job-agent keeps it in your computer's password
store. Delete it in your email account any time, and **Disconnect** in
Settings removes it from your computer.

**Can it update my applications when an employer emails me?**
Yes, if you tick **Look for replies from employers I applied to** under
**Job-alert emails** in Settings. When it checks your email, it spots
interview invitations, rejections, offers and "we received your application"
emails from companies on your [Pipeline](#pipeline). Each shows under
**Needs your attention** with the sentence it found:
- **Move to …** changes the job's status.
- **Not right** dismisses it.

Nothing changes until you click, and those emails are never moved or deleted.

**Does it work with Outlook or Hotmail?**
Not by connecting: Microsoft no longer lets apps sign in with a password. Use
**Import alert email** on the [Jobs](#jobs) tab instead.

## Keeping track

**How do I keep track of where I've applied?**
Change a job's status on the [Jobs](#jobs) tab, or drag it on the
[Pipeline](#pipeline). Click a job to add notes and a next step, like
"Phone screen" on Thursday. Status changes are recorded for you.

**How do follow-up reminders work?**
When an application has had no news for 14 days, it shows under **Needs your
attention** and is flagged on the Pipeline. Click **I followed up** once you
have. Adding a note or a next step also restarts the clock. To change the
number of days, or turn reminders off with 0, go to **Reminders** in
[Settings](#settings).

**What is "How far your applications get"?**
At the bottom of the Pipeline: how many of your applications reached an
interview or an offer, by where you found the job and by match score. It shows
where your time pays off.

## Your resume and applying

**Where do I add my resume?**
In [Settings](#settings), under **Profile > Resume file**, click **Choose
File**. It saves right away. Uploading a new version replaces the old one.

**Can I upload a PDF resume?**
Not yet: job-agent works with Word documents (.docx). In Word or Google Docs,
use **Save as** or **Download** and pick .docx.

**Can it tailor my resume for a job?**
Yes, with AI (see **AI features** below).
1. Click the job, then **AI match & tailor resume**.
2. Tick the suggested rewordings you want. You can edit them first.
3. Click **Save tailored resume**.

You get a copy for that job with only those lines changed. It's used when you
apply and can be downloaded from the job. Your original resume never changes.

**Does it make things up on my resume?**
Never. Only lines already on your resume can change, a change can't add a
number your resume doesn't have, and nothing changes unless you tick it.
Tailored copies are deleted after 30 days, except for jobs you applied to.

**Does it apply to jobs for me?**
It fills in the application form, but you always check it and click
**Submit** yourself. Applications go out under your name, so job-agent never
sends one on its own.

**Why do I have to reread the job description before applying?**
When you apply to lots of similar jobs, it's easy to miss what this one asks
for. **Apply** shows the posting again first. If you applied to a similar
one, the lines only this posting has are highlighted.

**Which application forms can it fill?**
Greenhouse and Ashby work best. For Workday and iCIMS you sign in to the
company's site first and fill in more yourself. Anything it isn't sure about
is marked `NEEDS YOU`.

## AI features (optional)

**Do I need AI to use job-agent?**
No. Everything works without it, and nothing is set up until you click an AI
button.

**I pay for Claude or ChatGPT. Can I use that?**
Yes: click **Copy prompt** and paste it into claude.ai or chatgpt.com. A
subscription doesn't include an API key, so answers inside job-agent need a
separate pay-per-use key.

**What can AI do?**
- **AI match & tailor resume** on a job: a summary, what's missing, and
  rewordings you can save as a tailored resume.
- **Describe your search in a sentence** in the first-run setup: suggests
  job titles, keywords and locations to check before saving.
- **Suggest titles from my resume** under your job titles: 5 to 8 titles that
  fit, each with the resume line it's based on.
- **Find companies for me** under Sources: a wide list of companies hiring for
  your titles, each checked for open jobs.
- **Read job emails job-agent doesn't recognise** under Job-alert emails:
  turns alerts from other job sites into jobs too.

**What gets sent to the AI provider?**
Only what the feature you clicked needs: the job description and your resume
for AI match, your resume for title suggestions, your sentence for the setup,
your job titles, location and companies to hide for finding companies, and
unrecognised alert emails if you ticked that option. LinkedIn, Indeed,
Glassdoor and ZipRecruiter alerts are always read on your computer.

**Where is my API key kept, and how do I remove it?**
In your computer's password store, never in a file. job-agent only ever shows
its last four characters. To remove it, click any job, then **AI match &
tailor resume**, then **Forget API key**.

## Using job-agent from Claude

**Can I ask Claude about my job search?**
Yes. Connect job-agent to the Claude Desktop app (or another AI app that
supports MCP) and ask in plain words:
- "What new jobs match me today?"
- "What's waiting on me?"
- "Move job 12 to interviewing and add a phone screen on Friday."
- "Find more companies hiring for my titles."

Claude uses the same jobs and settings as this dashboard, so changes show up
in both.

**How do I connect it to Claude Desktop?**
1. Install Claude Desktop from claude.ai/download and open it once.
2. In [Settings](#settings), under **Use job-agent from Claude**, click
   **Add to Claude Desktop**.
3. Quit Claude Desktop completely (on Windows, right-click its icon by the
   clock and choose **Quit**), then open it again.

To check, open **Settings > Developer** in Claude Desktop: job-agent should
be listed as running. Then just ask Claude about your job search.

**What is MCP?**
Model Context Protocol: a standard way for AI apps to use tools on your
computer. You don't need to know anything about it; the button above sets it
up.

**Do I need to keep the dashboard open?**
No. Claude starts job-agent's helper on its own when it needs it. You can use
the dashboard and Claude at the same time.

**Does it upload my job search somewhere?**
job-agent itself stays on your computer, and nothing is hosted online. But
what Claude reads to answer you, like job titles, descriptions and your
notes, goes to Claude like anything else you share in a chat.

**What can Claude do, and what can't it?**
It can find and read your jobs, change a job's status, add notes and next
steps, accept or dismiss email updates, look for new jobs, check your
job-alert email, and find and add companies. Claude Desktop asks you before
each action unless you allow it.

It can't apply to jobs, delete anything, change your email or AI key, or see
any password.

**I use Claude Code or another AI app.**
In [Settings](#settings), under **Use job-agent from Claude**, copy the
command for Claude Code, or open **Other MCP apps** for the settings to paste
into your app.

**job-agent doesn't show up in Claude Desktop.**
- Make sure Claude Desktop was fully quit and reopened, not just closed.
- Click **Add to Claude Desktop** again. If you moved or updated job-agent,
  this points Claude to the new place.
- Still missing? In Claude Desktop, open **Settings > Developer**: job-agent
  is listed there with any error.

## Privacy and your data

**Where is my information stored?**
Only on your computer. With the Windows installer it's in
`%LOCALAPPDATA%\job-agent` (paste that into File Explorer's address bar);
otherwise it's in the job-agent folder.

**Does anything leave my computer?**
Only what you ask for: searches of the job pages you added, application forms
you choose to fill, your email provider if you connect it, and the AI
provider if you use one. The dashboard only accepts connections from your own
computer. If you connect Claude, what Claude reads to answer you goes to
Claude.

**Does it store my passwords?**
Never your real passwords. For sites that need a sign-in, you sign in yourself
in a browser window. An email app password or AI key goes in your computer's
password store, not in a file.

**How do I back up my job search?**
Copy `jobs.db`, `config.json`, `profile.json` and the `resume` folder from
the place above to somewhere safe.

## Updates and problems

**How do I update job-agent?**
On Windows, download and run the new `job-agent-setup.exe`; your settings and
jobs are kept. Otherwise download the new version, then run the start script.

**How do I uninstall it?**
1. Click **Turn off** next to **Daily check** at the top, if it's on.
2. Remove your AI key, if you saved one (see above).
3. On Windows, remove job-agent in **Settings > Apps**. Otherwise delete the
   job-agent folder.

Your information stays where it's stored (see above) until you delete it.

**Something went wrong during setup.**
Run the start script again; it picks up where it left off.

**My question isn't here.**
Ask on the project's [GitHub page](https://github.com/michaeldinhmai/job-agent/issues).
