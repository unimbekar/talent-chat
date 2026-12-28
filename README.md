# Janus Soft recruiting assistant

This repository is the recruiting assistant for [Janus Soft Inc.](https://www.janus-soft.com): a public job chat and a recruiter desk. Phase 1 runs on an NVIDIA DGX Spark with Docker Compose. The public site is the AWS stack in [aws_deploy.md](aws_deploy.md). Recruiters there sign in with a `@janus-soft.com` Google account and can import résumés from Drive or from S3. Email sending is still a later phase.

To stand the same stack up on a new machine, start at [Recreate on another machine](#recreate-on-another-machine). Day-to-day start and stop stay in [Start, restart, and stop on the DGX Spark](#start-restart-and-stop-on-the-dgx-spark).

## Design

Two rooms share one building. Visitors never enter the recruiter room.

A visitor on `/jobs` asks in ordinary language. `/chat` redirects there. The answer is a sentence plus cards. Each card quotes the line from the posting that matched. The public database role can read jobs and cannot read candidates, emails, or phone numbers. A test fails if public code imports the recruiter modules.

A recruiter on `/admin` works the other direction. Jobs are crawled from the careers page. Résumés come from a library folder, a Google Drive folder, or an S3 prefix. The desk keeps the newest PDF, DOC, DOCX, or TXT per person. A match is the share of mandatory posting lines the résumé covers. Below 50% the person is not listed. At 90% the match is strong. A tool named in the job title has to appear on the résumé.

The model does not choose the jobs or the people. Search, filters, and scores are code. The model writes the short sentence after the cards are already chosen, and it reads a question when a recruiter asks Find. When the model is down, the cards and the lists still appear.

![Overall design](docs/diagrams/29-overall-design.png)

On the Spark, Web is Next.js and the model is Ollama. On the public host, Caddy is the only open door and the sentence is written by Bedrock. Postgres stays on the machine. The same API image runs in both places.

### A visitor asks

The cards return before the model speaks. The page then asks for the written sentence and replaces the plain summary only if that sentence arrives.

![A visitor asks](docs/diagrams/30-visitor-asks.png)

A line that says the tool is excluded does not count. “Spring Framework” still counts for Spring Boot, and the card shows that sentence. Closed postings are a separate list.

### A recruiter files a folder

Check comes first. The import starts only after the page has shown how many people it found.

![A recruiter files a folder](docs/diagrams/31-recruiter-files.png)

Offer letters and invoices stay out. A second import of the same person updates the record. Nothing is emailed.

## A look at the product

The careers page is the front door. A visitor browses every open role, asks a question in ordinary language, and applies with a résumé. Admin sign in and Recruiter sign in are separate doors. A visitor never reaches the desk, and the desk never answers from the public page.

![The careers page](docs/screens/careers-board.png)

The board is the catalog. Each card has the title, the requisition code, the city, and a short excerpt from the posting. Apply starts an application. Full description opens the posting. Ask about this sends that role to the panel on the right. The examples there are real questions: a skill, a city, or a company document such as benefits.

![Open jobs](docs/screens/careers-jobs.png)

Full description is the posting itself. Mandatory lines and desired lines are listed under the narrative. Clearance wording is shown to the visitor. When a résumé is scored, that wording is not treated as a skill.

![A job posting](docs/screens/job-detail.png)

Apply reads the résumé before anything is stored. The score is the share of required lines the file actually shows. Missing lines come first. For a line the résumé does not show, the candidate can write a full sentence about how they meet it, or leave the box blank. A few words are refused so they can rewrite the sentence or clear it. The application still goes through when every box is blank. The résumé is kept only when they submit, and only when they attest a current TS/SCI with a Full Scope Polygraph.

![Matching a résumé while applying](docs/screens/apply-match.png)

The recruiter desk is the other room. An admin and a recruiter sign in through different doors. The public page cannot open either one.

![Desk sign in](docs/screens/desk-signin.png)

After sign-in, Jobs is the list of open postings. The title and Details both open that requisition, for an admin and for a recruiter. The posting is the same description candidates read before they apply. A copy icon puts that description and the public apply link on the clipboard for an email. The page forms a LinkedIn search that always requires TS/SCI and a full-scope polygraph, plus the role words and city, and opens it in the browser where a Recruiter seat is already signed in. A pasted profile link is saved on that job.

Review is the next step wherever a person is tied to a job: on the pipeline, on a job, on a submission, on a candidate’s profile, and in reports. It shows the lines the résumé covers, the years of experience read from that résumé, and the lines still missing. A sentence the candidate wrote at apply is already filled in. An admin or a recruiter can edit those sentences and download a résumé that includes them. The file the candidate uploaded is not changed.

Pipeline is one person sent for one job, from Submitted through salary and interview to Selected. Each row has Review. When everyone in the current list is for one job, Review at the top compares that whole list. Find asks for people in plain words. Match ranks one résumé against open jobs. Ingest keeps the newest résumé for each person. None of these screens are on the public site, and none of them send mail when you copy an address.

| File | What it is |
| --- | --- |
| [INDEX.md](INDEX.md) | Index of every Markdown file in this repository, with one to three lines on what each file does. |
| [README.md](README.md) | The design, the screens, how to recreate the stack on another machine, how to run Phase 1, and how a résumé is scored. |
| [SPEC.md](SPEC.md) | Product specification. Section 5 records both the stored rank score and the line coverage the recruiter sees. |
| [ARCHITECTURE.md](ARCHITECTURE.md) | How the pieces fit, including the Review screen. |
| [postgres.md](postgres.md) | Database setup: connect, read, purge, and troubleshoot `talent`. |
| [llm.md](llm.md) | The chat model (`qwen3.6` on Ollama) and the FastEmbed embedding model. |
| [workflow.md](workflow.md) | How `/chat` and `/admin` reach each API, and which container handles the call. |
| [KNOWLEDGE.md](KNOWLEDGE.md) | Knowledge base architecture, LangChain and LangGraph, and how a document question is answered. |
| [TESTING.md](TESTING.md) | How to run the project test script, and what each group covers. |
| [SECURITY.md](SECURITY.md) | Publish guardrails: what is already protected, what to test, and what to add before a public launch. |
| [deploy.md](deploy.md) | Phase 1.5: the public instance, Bedrock, private S3, Caddy, and backup restore. |
| [aws_deploy.md](aws_deploy.md) | CloudFormation deploy for `chat.janus-soft.com`, Google sign-in, and Drive or S3 ingest. |
| [docs/aws-resources.md](docs/aws-resources.md) | Diagram of every AWS resource the template creates, and the containers on the instance. |
| [docs/aws-flows.md](docs/aws-flows.md) | Diagrams for a visitor question, Google sign-in, and Drive or S3 import. |
| [docs/aws-cost.md](docs/aws-cost.md) | Monthly cost of this shape, and the pieces left out to keep it small. |
| [google_deploy.md](google_deploy.md) | Proposed Google Cloud design: Cloud Run, Cloud SQL, Vertex AI, and automatic résumé import from a Shared Drive. |
| [publish_jobs.md](publish_jobs.md) | Put `jobs.janus-soft.com` on a public DNS name so visitors do not land on the Spark Tailscale URL. |
| [publish_cloudflare.md](publish_cloudflare.md) | Publish at `talent.janus-soft.com` with Cloudflare, or on the public Tailscale Funnel address. DNS move, Tunnel from the Spark or a small server, Access for `/admin`, and the Google Sites button. |
| [PRODUCT.md](PRODUCT.md) | Selling Talent Chat to other firms: features, branding settings, onboarding, gaps to close, pricing, and roadmap. |
| [PROMPT.md](PROMPT.md) | The original Phase 1 kickoff. The application is already in this repository. |
| `docs/screens/` | Screenshots of the careers page, a posting, résumé matching at apply, and desk sign-in. The pictures do not include salary figures. |
| `docs/diagrams/` | Diagram sources (`.mmd`) and rendered PNGs. Re-render with `scripts/render-diagrams.sh`. |
| `tests/fixtures/careers/` | Snapshot of the live listing and detail pages (2026-09-27), used as parser fixtures. |

## Public chat

Open `/jobs`. The page lists every open job, as in [A look at the product](#a-look-at-the-product). `/chat` still opens this page. Ask the Desk, on the side, answers questions about those postings: a skill, a city, or a requisition code. Follow-up questions keep the earlier turns. The answer and the job cards come from the postings on file. A question such as “Which jobs require Spring Boot?” is matched against each posting’s requirement lines. A line that says the tool is excluded does not count. Related wording counts and is shown on the card, so a posting that requires Spring Framework is listed, with that sentence visible. Closed postings that name the tool are listed separately and marked closed. The assistant does not search candidates, emails, or phone numbers. A question about a company document, such as benefits, onboarding, or a procedure, is answered from the knowledge base instead of the job list. Those documents are uploaded on the recruiter desk under Knowledge. Documents marked internal are not shown to careers visitors. See [KNOWLEDGE.md](KNOWLEDGE.md).

## Recruiter desk

Sign in at `/admin`. The header is Dashboard, Jobs, Candidates, Pipeline, Review, and Update résumé. More holds Find, Match, Reports, Ingest, Knowledge, and the rest. Find is described in [Find candidates](#find-candidates). Ingest is described in [Ingest résumés](#ingest-résumés). Submissions are described in [Submission pipeline](#submission-pipeline). Reports are described in [Reports](#reports).

- **Jobs.** Open postings from the careers crawl. On the Jobs page, the title and Details both open that job. The page opens on the same description candidates read, with a copy button for email, then a LinkedIn query that always requires TS/SCI and a full-scope polygraph. The recruiter can edit the role words and open that search in their own signed-in browser. A pasted profile link is saved on that job. Requirements an admin can edit come next, then the people submitted for it and the résumés that cover at least 50% of the mandatory lines. Each matching candidate shows an email and a location, or “unknown” when either is missing. Check the people you want, then copy their addresses as a comma-separated list. Nothing is sent. Close a job with a note that explains why. Closed jobs stay closed when the careers page is crawled again, and the note stays with the job so you can read it later. Reopen puts the job back on the open list. Archive moves a closed job off that list. It stays closed, and a later recrawl does not open it. Return to closed puts it back on the closed list. A posting that disappears from the careers page is closed with the note “No longer listed on the careers page.”
- **Candidates.** The newest résumé on file for each person, with search and pages. Each row shows email and location, or “unknown”. Copy the addresses on the current page, copy every address in the desk as one comma-separated list, or check a few people and copy only those. Duplicate addresses are left out. Nothing is sent. A name opens that person’s profile: every job they have been submitted for, and notes that follow them.
- **Pipeline.** A submission is one person sent for one job. The stages are Submitted, Salary, Interviewed, Offer, and Selected. Rejected and Withdrawn end it and stay on the history. Salary is stored on that submission, so the same person can have a different number on another job. Comments sit on the submission and, separately, on the person. Delete removes a mistake. Withdraw keeps the record.
- **Reports.** Today, the last 7 days, the last 30 days, or a custom range. The page counts résumés ingested, submissions opened, and selected, rejected, or withdrawn moves. It lists people with a full-scope polygraph (FSP) or another clearance filter, and submissions whose recorded salary is greater than an amount you type. Charts cover daily activity, stage mix, clearance mix, salary bands, and the live pipeline. Export one list as CSV or the whole report as an Excel workbook.
- **Ingest.** Point at a folder and import every résumé in it. See [Ingest résumés](#ingest-résumés).
- **Knowledge.** Upload or paste any document: benefits, onboarding, a procedure, or a research note. Careers visitors can ask about documents marked for them. The chat retrieves the matching sections and the model answers only from those sections. Internal documents stay off the public site. See [KNOWLEDGE.md](KNOWLEDGE.md).
- **Match.** Upload a PDF, DOC, DOCX, or TXT, or open a résumé already on file. An empty file, a wrong type, or a file with almost no text shows a colored message. While the résumé is ranking, a progress bar stays on the page. Skills on the profile are tools and languages. Confirming ranks the résumé against open jobs. A card appears only when mandatory coverage is at least 50%. A strong match is at least 90%. Desired coverage is a separate percent and does not lower the mandatory score.
- **Review.** Pick one job and one résumé. The screen shows the mandatory and desired percents, the posting lines the résumé covers, and the lines it is still missing. When the résumé’s role and the job’s role do not overlap, the screen says so and shared wording is not counted.

A tool named in the job title has to be on the résumé. A Salesforce Developer posting does not list a résumé that never names Salesforce. A cybersecurity résumé is not listed against a Data Scientist job on the strength of generic words such as analysis or systems.

## Submission pipeline

Open Pipeline, a job page, or a candidate profile.

![Submission stages](docs/diagrams/32-submission-stages.png)

A job page lists everyone submitted for that requisition. A candidate profile lists every job that person has been submitted for, including ones that already ended. The stage history on a submission is append-only: moving someone from Rejected back to Submitted keeps the earlier rejection.

![Where a submission is edited](docs/diagrams/34-submission-screens.png)

A visitor applies from a job card. The form asks for a résumé, desired salary, a start date, years of experience, and whether they hold TS/SCI with a Full Scope Polygraph. That last answer is required. Without FSP the application is refused and nothing is stored. With FSP, the résumé is saved and the pipeline shows the person as Submitted for that job. The visitor cannot open the recruiter desk, change a stage, or read anyone else’s résumé.

The public chat cannot read submissions, comments, or salary. Those tables are granted only to the recruiter database role. The apply route writes through the server, not through the public database role.

## Application alerts

### Phone and desktop alerts (no email account needed)

The installed desk app can show an alert for each application on the careers page: "New application: A1001, Alex Rivera · UI/UX Developer · Chantilly, VA". Tapping it opens that submission. It uses standard Web Push, so there is no password, third-party account, or cost. The server makes its own signing key on first use and keeps it in the `push_keys` table. Alerts are encrypted for each device, so Google's, Apple's, or Mozilla's push service delivers them without being able to read them.

- **Android:** open the desk in Chrome (installed or not), tap **More**, then turn on **Alerts for new applications**, and allow notifications.
- **iPhone (iOS 16.4 or later):** add the desk to the Home Screen first, open it from there, then tap **More**, then **Alerts for new applications**.
- **Desktop:** click **Alerts** in the header.

A test alert arrives as soon as you turn alerts on. Turn alerts on separately on each device you want alerted. A device that is uninstalled or blocks notifications is removed the next time an alert is sent.

### Email

Each application on the careers page sends one email to the addresses in `NOTIFY_TO`. The email has the job, the applicant's name, email, phone, city, desired salary, start date, years of experience, clearance dates, and note, plus an **Open in the desk** link to the submission. The résumé is not attached; it stays in the desk. Reply goes to the applicant. A second application for the same job sends "Updated application". If sending fails, the application is still saved and the API log has the reason.

To send through Google Workspace:

1. On the sending mailbox (for example `desk@janus-soft.com`), turn on 2-Step Verification, then create an app password at [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords).
2. Add to `.env`:
   ```bash
   NOTIFY_TO=you@janus-soft.com
   NOTIFY_FROM="Janus Soft Recruiter Desk <desk@janus-soft.com>"
   SMTP_USERNAME=desk@janus-soft.com
   SMTP_PASSWORD=abcdefghijklmnop
   DESK_URL=https://spark-42c4.tail55e197.ts.net
   ```
3. Restart the API with `docker compose up -d api`, then send a sample: `docker compose exec api python -m app.notify`.

`NOTIFY_FROM` must be the mailbox itself or an alias of it, or Gmail rewrites the sender. Leave `NOTIFY_TO` empty to turn emails off.

## Reports

Open Reports. The range is this computer’s calendar: Today is local midnight through the end of today. A longer range groups the activity chart by week.

Salary on a report is the yearly amount saved on that submission. The desk does not guess a number out of the résumé text. A row appears only when the saved amount is greater than the figure you enter.

Clearance filters default to a full-scope polygraph, which is how FSP and “full scope” are stored. The polygraph and clearance bar charts always describe the whole desk, so you can see how rare a filter is before you export the matching names.

The public chat cannot open Reports.

## Desk assistant and quick search

Every recruiter page has **Ask the desk** in the lower right corner, or press Ctrl+J. The panel knows which page is open. On a job page, “Who fits this job?” means that job. On the Pipeline page, “What’s stuck?” means the board. The conversation carries across pages until you choose New chat.

The assistant reads through the same code as the pages, so its numbers match the screens. It has ten read-only lookups: find candidates, a candidate profile, find jobs, job details, ranked candidates for a job, fit check, pipeline, submission details, desk counts, and reports. Each answer shows the lookups it ran and the rows behind it, with Show all, Copy emails, and CSV.

It cannot change records. Ask it to close a job or move a submission and it points you to the page that does. A number or code in an answer must come from a lookup in that turn. If the model answers without looking anything up, the desk drops that answer and runs the Find page’s rule search instead. The same search runs when the model is down. A requisition code that does not exist is shown as “(unknown code)”.

Quick search (Ctrl+K, or **Search** in the header) matches jobs, candidates, and submissions as you type. Every word must match. Its last row hands the text to the assistant.

### Choose the model

The assistant uses `LLM_BACKEND`, `LLM_BASE_URL`, and `LLM_MODEL` unless these override them:

| Setting | Meaning |
| --- | --- |
| `ASSISTANT_BACKEND` | `openai_compat` (Ollama, vLLM) or `bedrock` |
| `ASSISTANT_MODEL` | Model name or Bedrock model ID |
| `ASSISTANT_MAX_STEPS` | Lookups per answer, default 5 |
| `LLM_REASONING_EFFORT` | `none` turns off Qwen thinking on Ollama. Leave it empty for a server that rejects the field. |

To move to AWS, set `ASSISTANT_BACKEND=bedrock`, `ASSISTANT_MODEL` to a Converse model with tool use (for example `us.anthropic.claude-sonnet-4-5-20250929-v1:0` or `us.amazon.nova-pro-v1:0`), and `AWS_REGION`, then restart the api container. Bedrock receives the same tools through the Converse API.

To test a question from the shell without the browser:

```bash
cd api
DATABASE_URL=postgresql+psycopg://app_admin:…@127.0.0.1:5432/talent \
LLM_BASE_URL=http://127.0.0.1:11434/v1 \
.venv/bin/python scripts/assistant_probe.py "Who fits A1001?" "Tell me about the first one" \
  --page '{"path": "/admin/jobs/A1001", "job_code": "A1001"}'
```

Set those variables on the command only. Do not export them: the test suite refuses to run unless every database URL names a `*_test` database, and that guard is the only thing between pytest and the live data.

## Phone app

The recruiter desk installs as an app on Android and iPhone from its HTTPS address (for example the Tailscale Funnel or Cloudflare URL). There is nothing to publish to an app store, and every change to the site reaches the phone on its next open.

- **Android (Chrome):** open the address, sign in, then tap **More**, then **Install the desk app**, or use Chrome's menu, then **Install app**.
- **iPhone (Safari):** tap **Share**, then **Add to Home Screen**.

On a phone the desk shows a tab bar (Dashboard, Jobs, Candidates, Pipeline, More), the assistant opens full screen and closes with Back, and a candidate profile has Call, Text, and Email buttons. Long-press the app icon for shortcuts to Ask the desk, Pipeline, Candidates, and Jobs. On Android, sharing text from another app (a LinkedIn post, an email) to the desk offers **Find matching candidates** or **Ask the desk about it**.

Only the app's own files are cached on the device. Candidate data, résumés, and assistant answers always come from the server, and when the phone is offline the desk shows an offline screen instead. When a new version is deployed, an **Update** button appears.

The icons in `web/public/icons` are drawn from `web/public/brand/logo.svg`. After changing the logo, run `node scripts/make-icons.mjs` in `web` and rebuild. Installation needs HTTPS (or `localhost`); a plain `http://192.168.x.x` address can be bookmarked but not installed.

## Ingest résumés

`/admin/ingest` reads a folder on the résumé library. A new install mounts the empty local folders `./data/resumes` at `/resumes` and `./data/library` at `/library`. This Spark keeps a gitignored `docker-compose.override.yml` that mounts its own library read-only. A path outside the configured library is refused.

Check the folder first. The page reports how many people it found, how many older copies it will skip, and how many other files it will ignore. Then start the import.

The import keeps one résumé per person:

- It reads PDF, DOC, DOCX, and TXT, up to 10 MB. Word 97 `.doc` files are read with `antiword`. A `.doc` that is really a DOCX is read as DOCX.
- The newest file wins. When two files share a timestamp, PDF ranks above DOCX, then DOC, then TXT.
- Another spelling of the same person in that person’s folder, including `JCordoba.doc` and `JCordoba_December2022.doc`, stays one record. A folder that holds several different people, such as `Non-FSP`, keeps them separate.
- Offer letters, invoices, salary sheets, and lock files (`~$…`) stay out.

While the import runs, the progress bar shows the percent and the résumé it is reading, with the person’s name under the file. When it finishes, that file remains as the last résumé read. Imported, already on file, and unparsed counts sit under the bar.

**Unparsed résumés** lists each file that could not be read, once, with the reason. A scanned image or a corrupt Word file lands here. Save it as a text-based PDF or DOCX and import that folder again. The same person is updated in place, so a second import does not add a second candidate.

The Candidates page can start an import of the default folder. It uses the same progress bar and the same Unparsed résumés list. Nothing is emailed.

## Find candidates

`/admin/find` answers plain questions such as “Find me all candidates with ServiceNow experience who live in Maryland.”

The language model only reads the question. It turns the sentence into filters: skills, home states to include or exclude, cities, roles, and keywords. It never sees a résumé and never chooses who is listed. PostgreSQL applies the filters, so a Maryland search cannot return a Virginia résumé. The filters used are shown above the list.

Each filter the model returns is checked against the question before it is used:

- A state counts only when the question names it (“Maryland”, “MD”) or names a city in it (“near Baltimore”). A named state the model leaves out is still applied.
- A skill counts only when it is a known skill named in the question. Other phrases the question uses become keywords the résumé must contain.
- A role counts only when the question uses a role word such as “engineers” or “testers”. “ServiceNow experience” is the skill ServiceNow, not the Service Now Engineer category.
- “Outside Virginia” excludes Virginia and also leaves out résumés with no known home state.

When the model is down, a keyword parser reads the same skills, states, and roles. It does not understand negation, and the page says when it was used.

A skill matches when it is on the parsed skill list or the résumé text names it. Aliases shorter than three letters, such as Go or R, match only the skill list.

### Home state

Each candidate has a `state` column, the two-letter home state derived from `location`. It is recalculated whenever the location changes, including recruiter edits on the Match screen.

The location comes from the résumé header, the name and contact lines. The body is not read. A city there is usually an employer, school, or client site, and filing it as home puts people in the wrong state. `PAT, IP`, `CACI, VA`, and `Lotus Notes, MS` are not places. `, MS` counts as Mississippi only with a ZIP code.

Many résumés list no home address. Those candidates have no state and do not appear in a state search. The page reports how many résumés matched the other filters but have no known state. Add a location on the Match screen to include one.

After upgrading, or after a large import, re-file every unconfirmed candidate's location:

```bash
docker compose exec api /app/.venv/bin/python -m app.relocate --dry-run   # print changes, save nothing
docker compose exec api /app/.venv/bin/python -m app.relocate             # save
```

The command re-reads each header with the parser, then asks the model about rows that still have no state. It keeps the model's answer only when the city it gives appears in the lines it was shown. Confirmed profiles keep the recruiter's location. `--no-llm` skips the model pass. With `qwen3.6` on the Spark, the model pass takes about 15 seconds per candidate.

## How a posting line is scored

The percentages on Jobs, Match, and Review are line coverage, computed when the page loads. They are not the stored blend of skill overlap and embedding similarity. That blend is still saved on the match row for a later outreach phase.

A mandatory or desired line counts when:

- The résumé has that line’s own tools. A vendor word repeated on every line, such as Oracle on an Exadata posting, does not by itself satisfy Oracle Linux or Exadata.
- The line offers alternatives (“such as Selenium, Cypress”, “Solr or Elasticsearch”, “Solr/Elastic”). Any one of those tools is enough.
- Words after “excluding”, “except”, or “other than” are not requirements. “Java, excluding JavaScript and Spring Boot” requires Java only.
- The line names no tool, and the résumé uses the same work words. “B.S.” counts as a bachelor’s degree when the field of study also matches.
- The line is about tuning a search cluster, and the résumé describes an Elasticsearch or Solr cluster.

Clearance wording is never a skill and never a reason to reject a file. Kubernetes and Docker are their own skills. A posting that only says “DevOps” does not match Kubernetes. CI/CD still maps to DevOps. Public chat search uses the same synonym table.

## What the original request got wrong

The product is right. The first write-up would have missed the budget, leaked candidate data, and failed skill search.

1. **Use the live careers pages, including detail pages.** `https://www.janus-soft.com/careers` returns 404. The live page is [`https://www.janus-soft.com/career`](https://www.janus-soft.com/career). Each opening links to `/jobs/NNNN`. The crawler re-reads the listing and every detail page. An admin description replaces the careers-page text and is not overwritten.
2. **Public search and admin matching are separate.** Visitors search open jobs. Recruiters upload résumés. The public assistant has no path that reads candidates: a separate Postgres role and an import-boundary test.
3. **PostgreSQL is the search index.** pgvector plus full-text search. No Elasticsearch, OpenSearch, Pinecone, or Redis.
4. **The DGX Spark builds and batches.** Production, later, is one small always-on instance in `us-east-1`. Keyword search still returns job cards when the language model is down.
5. **Résumés are PII.** Clearance text is parsed into admin-only fields. Social Security numbers are redacted before storage, logs, model calls, and embeddings. Do not upload classified documents or CUI.
6. **Email is a later phase.** Phase 1 does not send mail.
7. **Build in phases.** Phase 1 is this repository. The AWS site in [aws_deploy.md](aws_deploy.md) adds Google sign-in plus Drive and S3 import. The email queue is still later.

## Budget

Aim for about **$50–90 per month** after the AWS move. Hard ceiling **$300**. The figures below are planning numbers, not a quote.

| Piece | Planning cost | Why it is here |
| --- | ---: | --- |
| One `t4g.medium` (web, API, worker, Postgres) | ~$25–35 | Always-on public chat |
| 30 GB gp3 disk | ~$3 | Database and app |
| S3 for résumé files and nightly `pg_dump` | ~$1–5 | Original files stay out of the database |
| Amazon SES | under $1 at this volume | Approved outreach only, Phase 3 |
| Amazon Bedrock, Nova Micro or Nova Lite class | ~$10–40 | Chat answers and document structuring |
| Route 53 | ~$1 | DNS for the chat host |
| Application Load Balancer, OpenSearch, Elastic Cloud, Pinecone, Redis, Cognito | $0 | Leave them out of v1 |

Embeddings run in-process with `nomic-ai/nomic-embed-text-v1.5` via FastEmbed, 768 dimensions. Do not mix embedding models.

## Recreate on another machine

A new machine can run this project from git alone. Each new application starts with empty data stores and current dates. A clone does not receive this Spark’s database, uploads, résumé library, passwords, or saved desk settings. Follow the steps in order. Commands assume a Linux host with Docker.

### What the new machine needs

| Need | Why |
| --- | --- |
| Git | Clone `git@github.com:unimbekar/talent-chat.git` or `https://github.com/unimbekar/talent-chat.git` |
| Docker Engine and the Compose plugin | Builds and runs `web`, `api`, `postgres`, and `ollama-bridge` |
| About 20 GB free disk for images, plus room for the chat model | The API image bakes the embedding model. A local chat model is a separate download of roughly 20–25 GB |
| Outbound HTTPS | First start crawls `https://www.janus-soft.com/career` when `CRAWL_ON_START` is true |
| `aarch64` / `arm64`, or a plan for `x86_64` | `docker-compose.yml` pins `platform: linux/arm64` for the Spark and AWS Graviton |

Check the basics:

```bash
uname -m
docker compose version
docker info >/dev/null
```

On `x86_64`, either install the QEMU binfmt handlers and leave the arm64 pin, or edit every `platform: linux/arm64` line in `docker-compose.yml` to `linux/amd64` before the first build. Mixing the two platforms in one file will fail.

Ollama is optional for a first look. Keyword search, job cards, and résumé line coverage still work when the model is down. Chat sentences then say explanations are unavailable. Install Ollama only if you want those sentences. See [llm.md](llm.md).

Python, Node, and `uv` are not required to run the site. The images install their own runtimes. `uv` is only needed for the host test environment in [TESTING.md](TESTING.md).

### What git does not contain

These stay off GitHub. A clone is not a copy of the running Spark. The first start creates empty volumes for that install. Crawl times, applications, and settings dates begin when that install runs.

| Left behind | Where it lives on a running machine |
| --- | --- |
| `.env` | Repository root. Copy from `.env.example` and edit |
| Admin password hash | `secrets/admin_password_hash` |
| Jobs, candidates, desk accounts, settings | Docker volume named after that install’s Compose project |
| Uploaded résumés | Docker volume named after that install’s Compose project |
| Chosen chat model | `runtime/desired-model.json`, written by the desk |
| Ollama / vLLM weights | The host model server, not Compose |
| Résumé library | Empty `./data/resumes` and `./data/library` on a new install |
| AWS login for S3 ingest | Empty `./data/aws` on a new install |
| Spark library and AWS mounts | Gitignored `docker-compose.override.yml` on this Spark only |

Do not commit `.env`, `secrets/`, real résumés, database dumps, or `docker-compose.override.yml`. Do not restore another machine’s dump into a new install.

### Clone and prepare files

```bash
git clone https://github.com/unimbekar/talent-chat.git
cd talent-chat
cp .env.example .env
mkdir -p secrets runtime data/resumes data/library data/aws
```

Create `secrets/admin_password_hash` as a **file** before the first `docker compose up`. If that path is missing, Docker creates a directory there and sign-in cannot read a hash.

```bash
touch secrets/admin_password_hash
```

Set a session secret in `.env`:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Paste that value into `SESSION_SECRET`. Leave `ADMIN_PASSWORD_HASH` blank when you use the hash file.

Write the admin hash. The hash contains `$`. Compose expands `$` in `.env`, so keep the raw hash in the file:

```bash
# After the API image exists. Leave the terminal attached so the command can ask twice.
docker compose build api
docker compose run --rm --no-deps --entrypoint /app/.venv/bin/python api -m app.hashpw > secrets/admin_password_hash
```

That command asks for the password twice and writes only the hash. To pass the password on stdin instead:

```bash
printf '%s\n' 'your-password' | docker compose run --rm --no-deps -T --entrypoint /app/.venv/bin/python api -m app.hashpw > secrets/admin_password_hash
```

If `uv` is already installed on the host, this is equivalent:

```bash
cd api
uv sync --group dev
printf '%s\n' 'your-password' | uv run python -m app.hashpw > ../secrets/admin_password_hash
cd ..
```

Sign in later as `admin@janus-soft.com` with that password. After the first successful sign-in, a password change at `/admin/password` is stored in the database and is what sign-in checks from then on.

### Edit `.env` for the new host

Keep the database passwords in `.env` in agreement with the three `DATABASE_*` URLs. The example file uses local defaults. Change them on any machine that other people can reach.

Set these for the new host:

| Variable | What to set |
| --- | --- |
| `WEB_PORT` | Host port for the site. The example uses `3000`. This Spark uses `3010` |
| `SESSION_SECRET` | The random string above |
| `LLM_BASE_URL` | `http://host.docker.internal:11434/v1` when Ollama runs on the same machine |
| `LLM_MODEL` | An Ollama tag that `ollama list` shows, for example `qwen3.6:latest` |
| `PUBLIC_BASE_URL` | The URL people will type, such as `http://localhost:3000` |
| `RESUME_HOST_DIR` | Folder of résumés for Ingest. Leave `./data/resumes` on a new install |
| `RESUME_LIBRARY_HOST` | Parent library folder. Leave `./data/library` on a new install |
| `AWS_HOST_DIR` | AWS files for S3 ingest. Leave `./data/aws` unless this host has its own login |
| `COMPOSE_PROJECT_NAME` | Unique name when a second copy runs on the same machine |
| `CRAWL_ON_START` | `true` for a fresh database so the first start loads open jobs from the public careers page |

Keep the example résumé and AWS folders. A new install must not mount another machine’s library, database, or `~/.aws`.

```bash
mkdir -p data/resumes data/library data/aws
```

S3 ingest on a host that already has its own AWS login can set `AWS_HOST_DIR` to that host’s folder. The container does not keep its own access key.

### Language model on the new machine

The API reaches a host model through `host.docker.internal`. Ollama on this project listens on `127.0.0.1:11434`, so Compose starts `ollama-bridge` to forward `172.17.0.1:11434` to that local port.

```bash
# optional, for written answers
ollama pull qwen3.6:latest
ollama list
```

Leave `LLM_BACKEND=openai_compat`. The desk Settings page can switch among models that are already installed. A saved choice is written to `runtime/desired-model.json`, which is not in git. On a fresh clone the API uses `LLM_MODEL` from `.env` until an admin saves a model.

Qwen 3.8 NVFP4 on port `18765` is a Spark vLLM setup. A new machine does not need that server. Details are in [llm.md](llm.md).

Embeddings stay inside the API image (`nomic-ai/nomic-embed-text-v1.5`). Do not point embeddings at Ollama’s `nomic-embed-text`.

### Start and verify

From the repository root:

```bash
docker compose up -d --build
docker compose ps
```

The first build takes several minutes. `ollama-bridge` uses the `talent-chat-api` image, so build `api` first if Compose tries to pull that name and fails:

```bash
docker compose build api
docker compose up -d --build
```

`postgres` and `api` should become `(healthy)`. `web` waits for `api`. The first start can take up to a minute while migrations run and the careers crawl fills jobs.

Use the port from `WEB_PORT`:

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18000/health
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:${WEB_PORT:-3000}/jobs
```

Both should print `200`. Then open:

- Careers: `http://localhost:<WEB_PORT>/jobs`
- Benefits: `http://localhost:<WEB_PORT>/jobs/benefits`
- Take-home: `http://localhost:<WEB_PORT>/jobs/pay`
- Desk: `http://localhost:<WEB_PORT>/admin`

On this Spark the editor browser refuses `localhost`. Use the LAN address in [Start the first time](#start-the-first-time). Postgres stays on `127.0.0.1:5432`. The API is published on `127.0.0.1:18000`.

A fresh database has jobs after a successful crawl and no candidates until someone applies or you import résumés. Crawl finish time, application times, and saved settings dates are written by that install. Settings such as theme, take-home, and the benefits banner start from the code defaults until an admin saves them.

Add a recruiter after the stack is healthy:

```bash
docker compose exec -it api python -m app.desk_users add recruiter@janus-soft.com --role recruiter --name "Recruiter"
```

The command asks for the password. It does not take the password as an argument.

If chat explanations stay unavailable, run `scripts/troubleshoot.sh` and read [llm.md](llm.md).

### Each new application starts empty

A clone creates its own Postgres volume, uploads volume, résumé folders, and admin hash. It does not attach to this Spark’s `talent-chat_pgdata`, `talent-chat_uploads`, Synology library, or host AWS files. Do not copy a dump, uploads archive, `.env`, or password hash from another machine into a new install.

If a second copy must run on the same computer, give it a different folder, a different `COMPOSE_PROJECT_NAME`, and free ports. Compose then creates a separate pair of volumes. The first crawl writes that install’s own dates.

### This Spark, after a recreate

These values are true of the current Spark. A new machine should use its own addresses and paths.

| Item | This Spark |
| --- | --- |
| Checkout | `~/spark-dev-workspace/projects/talent-chat` |
| CPU | `aarch64` |
| `WEB_PORT` | `3010` |
| Careers on the LAN | `http://192.168.1.189:3010/jobs` |
| Résumé library | `/mnt/synology/janus-soft`, mounted only by the local override |
| Model server | Ollama on the host, optional vLLM on `18765` |

## Run Phase 1 on the DGX Spark

The Compose stack is `web`, `api`, `postgres` (`pgvector/pgvector:pg16`), and `ollama-bridge`. Images are built for `linux/arm64`. The full checklist for a new computer is [Recreate on another machine](#recreate-on-another-machine).

1. Copy the environment file and set a session secret:

   ```bash
   cp .env.example .env
   mkdir -p secrets runtime
   ```

   Set `SESSION_SECRET` to a long random string. Leave `ADMIN_PASSWORD_HASH` blank if you use the hash file below. On this Spark, set `WEB_PORT=3010` if that is the port you already publish. Keep `docker-compose.override.yml` on this machine so Ingest still sees the Spark library. A clone does not get that file.

2. Create the admin password hash (argon2id). The hash contains `$` characters. Docker Compose expands `$` in the project `.env`, so either write each `$` as `$$` in `ADMIN_PASSWORD_HASH`, or store the raw hash in a file. Create `secrets/admin_password_hash` as a file before the first start (`touch secrets/admin_password_hash` is enough until the hash is written):

   ```bash
   cd api
   printf '%s\n' 'your-password' | uv run python -m app.hashpw > ../secrets/admin_password_hash
   ```

   If `uv` is not installed, build the API image and run `python -m app.hashpw` inside it, as in [Clone and prepare files](#clone-and-prepare-files).

   `docker-compose.yml` mounts `secrets/admin_password_hash` at `/run/secrets/admin_password_hash` and sets `ADMIN_PASSWORD_HASH_FILE` to that path. `secrets/` and `.env` are gitignored. After the desk is running, sign in as `admin@janus-soft.com` with that password. A signed-in recruiter can change the password at `/admin/password`. That change is stored in the database and is what sign-in checks from then on.

3. Point the language model at the server already running on the Spark (Ollama, NIM, or vLLM):

   ```bash
   LLM_BASE_URL=http://host.docker.internal:11434/v1
   LLM_MODEL=qwen3.6:latest
   ```

   Compose adds `host.docker.internal` so the API container can reach a model server on the host. Keyword search and résumé line coverage still work when that server is stopped. Explanations then say they are unavailable. The desk can later save a different installed model in Settings.

4. Start the stack from the repository root:

   ```bash
   docker compose up -d --build
   ```

   Day-to-day start, restart, and stop commands are in [Start, restart, and stop on the DGX Spark](#start-restart-and-stop-on-the-dgx-spark).

   Public careers page: `http://localhost:<WEB_PORT>/jobs`

   Recruiter sign-in: `http://localhost:<WEB_PORT>/admin`

   `WEB_PORT` defaults to 3000. This Spark uses `3010`. If that host port is taken, set `WEB_PORT` in `.env` and open `http://localhost:<WEB_PORT>/jobs`.

   Postgres is published only on `127.0.0.1:5432`. The API is published on `127.0.0.1:18000`. The first start crawls `https://www.janus-soft.com/career` when `CRAWL_ON_START` is true.

## Start, restart, and stop on the DGX Spark

Run every command from the repository root (`~/spark-dev-workspace/projects/talent-chat`). The stack has four containers: `postgres`, `api`, `web`, and `ollama-bridge`. Ollama is not part of Compose. It runs on the Spark as a systemd service.

### Stop and start

Stop the site and leave the containers in place:

```bash
docker compose stop
```

Start those same containers again. This does not rebuild images:

```bash
docker compose start
```

`docker compose up -d` is the command to use when the containers were removed, or when `docker-compose.yml` or `.env` changed. It recreates only what changed. `docker compose up -d --build` rebuilds images first. Use that after editing code under `api/` or `web/`.

### Start the first time

1. Make sure Ollama is up and the chat model is present:

   ```bash
   systemctl status ollama --no-pager   # start it with: sudo systemctl start ollama
   ollama list | grep qwen3.6
   ```

   If Ollama is down, the stack still starts. Keyword search and line coverage work, and chat explanations say they are unavailable.

2. Start the stack in the background:

   ```bash
   docker compose up -d --build
   ```

   `-d` returns the prompt. Without it the stack stops when you close the terminal. The first build takes several minutes. Later starts reuse the images.

   On a fresh machine, `ollama-bridge` uses the `talent-chat-api` image. If Compose tries to pull that image and fails, build it first with `docker compose build api`, then run the `up` command again.

3. Check that it is healthy:

   ```bash
   docker compose ps
   ```

   `postgres` and `api` should show `(healthy)`. `web` waits for `api` to become healthy, which can take up to a minute on the first start while the careers crawl runs.

4. Open the app. The host port comes from `WEB_PORT` in `.env` (this Spark uses `3010`; the default is `3000`):

   - Public careers page: `http://localhost:<WEB_PORT>/jobs`
   - Recruiter desk: `http://localhost:<WEB_PORT>/admin`

   From the editor browser on this machine, `localhost` is refused. Use the Spark LAN address, `http://192.168.1.189:3010/jobs`. From a laptop over Tailscale, use the Spark's Tailscale address, `http://100.65.241.97:3010/jobs`. The web port listens on all interfaces. Postgres stays on `127.0.0.1` only.

### Restart

Choose the restart based on what changed.

| What changed | Command |
| --- | --- |
| Nothing; a container is stuck | `docker compose restart api` (or `web`, `postgres`, `ollama-bridge`) |
| `.env` or `docker-compose.yml` | `docker compose up -d` — `restart` does not reload `.env` or a new volume mount |
| Code under `api/` or `web/` | `docker compose up -d --build api web` |
| `aws login` was renewed on the Spark | `docker compose restart api` |
| Ollama itself | `sudo systemctl restart ollama`, then `docker compose restart ollama-bridge` if chat explanations stay unavailable |
| Everything | `docker compose down && docker compose up -d --build` |

Set `CRAWL_ON_START=false` in `.env` if you restart often and don't want the API to re-crawl the careers page on each start.

### Stop and remove

```bash
docker compose stop    # stop containers, keep them for a fast start later
docker compose down    # stop and remove containers and the network
```

Both keep your data. Jobs, matches, and admin sessions live in the `talent-chat_pgdata` volume. Uploaded résumés live in `talent-chat_uploads`.

`docker compose down -v` also deletes both volumes. That erases the database and every uploaded résumé. Use it only when you mean to start from an empty database.

### Troubleshoot

```bash
docker compose ps
docker compose logs api --tail 80
docker compose logs -f api                  # follow API logs; Ctrl+C stops following
docker compose logs web --tail 50
docker compose logs ollama-bridge --tail 20 # should show the 172.17.0.1:11434 listen line
docker compose top                          # processes inside each container
docker stats --no-stream                    # CPU and memory right now
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:3010/jobs   # expect 200; use WEB_PORT if it is not 3010
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:3010/api/health    # expect 200
docker compose exec api /app/.venv/bin/python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read())"
ss -ltnp | grep 3010                        # who owns the web port
```

| What you see | What to run |
| --- | --- |
| `docker compose ps` shows `api` unhealthy or restarting | `docker compose logs api --tail 100`. The usual cause is Postgres not ready yet, or a failed migration |
| Chat page loads and explanations say they are unavailable | `systemctl status ollama --no-pager`, then `docker compose logs ollama-bridge --tail 20` |
| Port 3010 refuses connections on the Spark | `docker compose ps`. If `web` is missing, `docker compose up -d`. If the port is taken, change `WEB_PORT` in `.env` and run `docker compose up -d` |
| Editor browser says connection refused for `localhost` | Open `http://192.168.1.189:3010/jobs` |
| S3 check says the server has no AWS credentials | Run `aws login` on the Spark, then `docker compose restart api`. The API container reads `~/.aws` from the Spark. It does not keep its own access key |
| S3 check says the login credential provider needs `botocore[crt]` | Rebuild the API image: `docker compose up -d --build api` |
| A code change is not on the page | `docker compose up -d --build api web` |
| Compose fails on `linux/arm64` or `no matching manifest` | This file pins arm64. On `x86_64`, change the platform lines or install QEMU, as in [Recreate on another machine](#recreate-on-another-machine) |
| Admin sign-in fails on a new machine | Confirm `secrets/admin_password_hash` is a file with an argon2 hash, not a directory. Recreate the hash if Docker created a folder at that path |
| Ingest cannot see the Spark résumé share | Confirm `docker-compose.override.yml` is present on this Spark, then `docker compose up -d`. A clone should use `./data/resumes` and `./data/library` |
| `api` fails to start because a bind mount is missing | Create `secrets/admin_password_hash`, `runtime/`, `data/resumes`, `data/library`, and `data/aws` |

Do not commit real résumés, `.env`, or `secrets/`. Use synthetic résumés in git. On this Spark, `aws login` plus the `~/.aws` mount lets Ingest read an S3 folder such as `/janus-soft-jobs-chat/Resume-Refined/AI Engineer`. On the AWS site, a recruiter signed in with Google can import a Drive folder, or files already in S3.

The public site is a separate machine. [deploy.md](deploy.md) covers that instance, Bedrock, the private bucket, and Caddy.
