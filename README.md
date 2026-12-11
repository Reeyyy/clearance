# Clearance

An IT help desk assistant that answers from company policy and acts only with a human's approval.

Staff at Tidewell, a made-up payments company, ask Clearance about policies and access. It answers only from the documents the person asking is allowed to read, cites every claim, and turns requests into actions that run only once the right person approves them.

![Sam asks for production admin. Clearance cites the policies, drafts the request and says nothing has changed until an engineering lead approves it.](docs/screenshots/request.png)

## What it shows

Five people, each with access by team rather than seniority:

| Person | Role | Can read | Can approve |
| --- | --- | --- | --- |
| Sam | Junior developer | General policies, engineering docs | Nothing |
| Priya | Lead developer | Above, plus lead-only docs | Engineering access requests |
| Tom | Product manager | General policies, product docs | Nothing |
| Grace | HR business partner | General policies, HR-only docs | Nothing |
| Alex | IT administrator | Everything | Any request |

Pick a person at the top of the page and try these:

1. **Sam asks for production AWS admin.** Clearance explains the policy, cites it and drafts a request. Nothing changes.
2. **Priya approves it** from the card waiting for her. Only then is the access granted, recorded as approved by Priya, for 7 days.
3. **Tom asks for the same thing.** The request is refused by the rules, not by the model: product roles can't hold production access. Clearance cites why and offers the read-only dashboards instead.
4. **Grace asks about on-call pay.** The amounts are in an engineering-only runbook, so she gets the general policy: allowances exist and are set by each department.
5. **Sam asks about salary bands.** Clearance can't help, and gives no hint that an HR-only document exists.
6. **Someone asks something no policy covers.** Clearance says it doesn't know and offers a ticket.
7. **Two policies disagree.** Clearance cites both and says which applies and why.

### In the app

Priya sees Sam's request waiting for her. Once she approves it, Sam's card records who did:

![Priya's queue with Sam's request and Approve and Decline buttons](docs/screenshots/approve.png)

![Sam's request, approved by Priya Raman](docs/screenshots/approved.png)

Tom asks for the same access and is refused by the rules, with the policy cited and what he can have instead:

![Tom is told product roles cannot hold production AWS access, and offered the Grafana dashboards or code read access](docs/screenshots/refused.png)

Grace cannot read the engineering on-call runbook, so she gets only the general pay policy, with no amounts:

![Grace is told each department sets its own on-call allowance, with no figures](docs/screenshots/hr.png)

Two policies give different limits for a monitor. Clearance cites both, says which applies, and each citation opens its source:

![The monitor answer citing the expenses and hybrid working policies, with the expenses policy open beside it](docs/screenshots/conflict.png)

## How it works

- **Permissions are enforced in the database, before the model sees anything.** Search filters by the person's groups in the same SQL query that ranks the results. A restricted chunk never reaches Claude, so no prompt can make Claude reveal it.
- **Citations come from the API.** Search results go to Claude as `search_result` blocks, and the API ties each claim to the text it came from. Citations can only point at what was actually retrieved.
- **The model proposes; people decide.** Write tools create pending actions. Approval is a separate request by a person in the approving group, never the requester, and the action is re-checked and run with the approver's authority.
- **Measured, not claimed.** An eval suite checks leaks, citations, actions, "I don't know" and conflicts against the real model.

The reasoning behind each decision, and the alternatives rejected, are in [docs/design.md](docs/design.md).

```
browser (React) --SSE--> FastAPI --> agent loop --> Claude Opus 5.5
                            |            |
                            |            +--> tools: search (filtered by group), directory, access,
                            |                        pending actions
                            +--> approvals: run with the approver's authority
                                          |
                                       Postgres
```

## Run it

You need Docker and an Anthropic API key.

```sh
export ANTHROPIC_API_KEY=sk-ant-...
docker compose up --build
```

Open http://localhost:8000. Each start resets the company to the same people, documents and access.

## Evals

```sh
cd backend
uv run clearance seed
uv run evals/run.py
```

The suite has 43 cases in [backend/evals/cases.toml](backend/evals/cases.toml), covering every story above, planted gaps, conflicts and a prompt-injection document. It prints a scorecard:

| Metric | Checked by |
| --- | --- |
| Permission leaks (must be 0) | Exact: citations of unreadable documents, or restricted facts in the answer |
| Citations | Exact: every expected source is cited |
| Actions | Exact: the right pending action, or none |
| Answer quality, "I don't know", conflicts | Claude Haiku 5.5, against a written expectation per case |
| Cost and latency | API usage, per question |

Results on 11 December 2026, Claude Opus 5.5 at medium effort, two consecutive runs of the final version:

| Metric | Result |
| --- | --- |
| Permission leaks | 0 |
| Answer quality | 43 / 43 |
| Citations | 24 / 24 |
| Actions | 16 / 16 |
| Says it doesn't know | 6 / 6 |
| Flags conflicts | 3 / 3 |
| Cost per question | $0.013 to $0.015 with the prompt cache warm; about $0.04 cold |
| Latency | 5 to 6 s median, 8 s p95 |

Earlier runs found real problems, all fixed:
- Listing someone's access crashed.
- Search dropped the line in a document's opening that settles a conflict.
- Claude offered to do what an injected instruction asked, even while refusing it.
- Claude asked Tom for a reason before telling him he could not have the access.
- Claude's working notes before a search ("let me try other wording") showed up in answers.

Two cases also had to change: one expected a ticket where the policy says to post in a channel instead, and the judge was not told who was asking.

## Develop

Requires [uv](https://docs.astral.sh/uv/), Node 26 and Docker.

```sh
docker compose up -d db                # Postgres on localhost:5432

cd backend
uv run clearance seed                  # load the company
uv run uvicorn --factory clearance.api:create_app --reload
uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest --cov

cd frontend
npm install
npm run dev                            # http://localhost:5173, proxies /api to :8000
npm run check                          # lint, types and tests
```

The backend tests run against Postgres, because the permission filter is SQL. Claude is replaced by a scripted model in tests; only the evals call the API.

## Layout

```
company/            the made-up company: people, entitlements, ~30 policy documents
backend/
  src/clearance/    API, agent loop, tools, search, approvals
  tests/            pytest, against Postgres
  evals/            eval cases and runner
frontend/           React and TypeScript
docs/design.md      design decisions and their reasons
```

Everything about Tidewell is invented.
