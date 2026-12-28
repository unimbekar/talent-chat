# Document index

This is the map of the Markdown files in this repository. Start with [README.md](README.md) if you want the product and how to run it. Use this page when you need to know which file to open next.

## Start here

| File | What it does |
| --- | --- |
| [README.md](README.md) | Product overview, screens, scoring rules, and how to run or recreate the stack. A new install starts with empty data stores. Open this first for day-to-day use and for standing the project up on another machine. |
| [INDEX.md](INDEX.md) | This list. One to three lines on every Markdown file in the repository. |
| [PROMPT.md](PROMPT.md) | The original Phase 1 kickoff text for a Cursor agent. The application is already built. Do not paste this into a chat that should keep the current matching rules. |

## Product and design

| File | What it does |
| --- | --- |
| [SPEC.md](SPEC.md) | Source of truth for what the product must do, including crawl rules, matching, the public/admin split, and later phases. Section 5 records both the stored rank score and the line coverage recruiters see. |
| [ARCHITECTURE.md](ARCHITECTURE.md) | How the pieces fit end to end, phase by phase, with diagrams. Records the review decisions that were folded into `SPEC.md`. |
| [workflow.md](workflow.md) | How a browser request for `/jobs` or `/admin` moves through the `web` and `api` containers. The browser talks only to `web`. |
| [KNOWLEDGE.md](KNOWLEDGE.md) | How recruiters upload documents and how a visitor question about benefits or a procedure is answered from those documents. Job search stays separate from this path. |
| [PRODUCT.md](PRODUCT.md) | How to package Talent Chat for other staffing firms: features, branding, onboarding, gaps, pricing, and roadmap. |

## Run, data, and tests

| File | What it does |
| --- | --- |
| [postgres.md](postgres.md) | How to connect to the `talent` database, which roles exist, how to read tables, and how to purge or troubleshoot Postgres. |
| [llm.md](llm.md) | Which chat model the Spark uses, how the API calls Ollama, and how FastEmbed embeddings stay separate from that model. |
| [TESTING.md](TESTING.md) | How to run `scripts/test-project.sh`, what each test group covers, the pre-publish checks, and a short live-site check that does not replace the script. |
| [SECURITY.md](SECURITY.md) | Protections already in the app, the checks to run before publishing, and the guardrails to add before a public launch. |

## Publish and deploy

| File | What it does |
| --- | --- |
| [deploy.md](deploy.md) | Phase 1.5 public instance: Bedrock, private S3, Caddy, nightly backup, and the restore drill. The Spark Compose stack stays separate. |
| [aws_deploy.md](aws_deploy.md) | CloudFormation steps for `chat.janus-soft.com`, Google Workspace sign-in, and Drive or S3 résumé import. |
| [docs/aws-resources.md](docs/aws-resources.md) | Diagram and list of every AWS resource the CloudFormation template creates, plus the containers on the instance. |
| [docs/aws-flows.md](docs/aws-flows.md) | Diagrams for a visitor question, Google sign-in, and Drive or S3 import on the public AWS site. |
| [docs/aws-cost.md](docs/aws-cost.md) | Planning figures for the monthly AWS bill, and the load balancer, NAT, and managed database that were left out. |
| [publish_jobs.md](publish_jobs.md) | How to put `jobs.janus-soft.com` on a public DNS name so the address bar does not show the Spark Tailscale URL. Options, current DNS, and the cutover. |
| [publish_cloudflare.md](publish_cloudflare.md) | How to publish at `talent.janus-soft.com` with Cloudflare, or on the Spark Tailscale Funnel address. Includes DNS, Tunnel, Access for `/admin`, and the Google Sites button. |
| [google_deploy.md](google_deploy.md) | Proposed Google Cloud design: Cloud Run, Cloud SQL, Vertex AI, and Shared Drive import. Nothing in this file is built yet. |

## Later product and sales

| File | What it does |
| --- | --- |
| [GO_TO_MARKET.md](GO_TO_MARKET.md) | Whether Talent Chat can be sold to other companies, who would buy it, how to charge, and what to do first. Market figures are estimates to check, not researched numbers. |
| [OUTREACH_AGENTS.md](OUTREACH_AGENTS.md) | Design for Phase 3 outreach agents: job discovery, candidate matching, email drafts, and orchestration. Nothing in this file is built yet. |

## Other folders that are not Markdown guides

| Path | What it holds |
| --- | --- |
| `docs/screens/` | Screenshots of the careers page, a posting, apply matching, and desk sign-in. |
| `docs/diagrams/` | Diagram sources (`.mmd`) and rendered PNGs. Re-render with `scripts/render-diagrams.sh`. |
| `tests/fixtures/careers/` | Saved copies of the live listing and detail pages, used as parser fixtures. |
