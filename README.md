# Clearance

[![ci](https://github.com/Reeyyy/clearance/actions/workflows/ci.yml/badge.svg)](https://github.com/Reeyyy/clearance/actions/workflows/ci.yml)

Most of what an IT team answers in a day is already written down somewhere: who can have production access, how much you can spend on a monitor, who approves what. Clearance is an assistant that answers those questions from the company's own policies, and turns "can I have access?" into a request that only goes through once the right person approves it.

It never sees a document the person asking couldn't open themselves, it cites every claim, and it can't change anything on its own.

![Sam asks for production admin. Clearance cites the policies, drafts the request and says nothing has changed until an engineering lead approves it.](docs/screenshots/request.png)

That's Sam, a junior developer, asking for admin on production before an on-call shift. Clearance finds the policies that apply, points out where two of them disagree, and drafts the request. Nothing has changed yet.

It runs on Tidewell, a payments company I made up, with five people and about thirty policy documents. None of it is real.

## Try it

Pick a person at the top of the page. Access goes by team, not seniority, so Grace in HR can read salary bands and Priya, a lead developer, can't.

| Person | Role | Can read | Can approve |
| --- | --- | --- | --- |
| Sam | Junior developer | General policies, engineering docs | Nothing |
| Priya | Lead developer | The same, plus lead-only docs | Engineering access requests |
| Tom | Product manager | General policies, product docs | Nothing |
| Grace | HR business partner | General policies, HR-only docs | Nothing |
| Alex | IT administrator | Everything | Any request |

Sam's request goes to Priya. It stays pending until she approves it, and then the access is granted for 7 days with her name on it.

![Priya's queue with Sam's request and Approve and Decline buttons](docs/screenshots/approve.png)

![Sam's request, approved by Priya Raman](docs/screenshots/approved.png)

Tom asks for the same access and gets refused. The rules decide that, not the model: product roles can't hold production access, so the request would fail even if Claude tried. Clearance says why, cites the policy and offers what Tom can have instead.

![Tom is told product roles cannot hold production AWS access, and offered the Grafana dashboards or code read access](docs/screenshots/refused.png)

Grace asks how much engineers get paid for being on call. The amounts are in an engineering-only runbook she can't read, so all she gets is the general pay policy: allowances exist and each department sets its own.

![Grace is told each department sets its own on-call allowance, with no figures](docs/screenshots/hr.png)

Two policies give different limits for a home monitor, £150 and £400. Clearance cites both and says which one applies and why. Each citation opens its source.

![The monitor answer citing the expenses and hybrid working policies, with the expenses policy open beside it](docs/screenshots/conflict.png)

A few more to try: as Sam, ask about salary bands (nothing comes back, not even a hint that the document exists), or ask anything no policy covers (Clearance says it doesn't know and offers to raise a ticket).

## How it works

Permissions are checked in the database, before Claude sees anything. Search filters by the person's groups in the same SQL query that ranks the results, so a restricted document never reaches the model, and no prompt can get it to reveal one.

Search results go to Claude as `search_result` blocks, and the API ties each claim in the answer to the text it came from. A citation can only point at something that was actually retrieved.

Claude can't change anything. Its write tools create pending actions, and approving one is a separate request by someone in the approving group, never the person who asked. The action is checked again and run with the approver's authority.

[docs/design.md](docs/design.md) has the reasoning behind each decision and what I rejected.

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

There are 43 cases in [backend/evals/cases.toml](backend/evals/cases.toml): every example above, questions no policy answers, conflicting policies, and a document with instructions planted in it for the model. It prints a scorecard:

| Metric | Checked by |
| --- | --- |
| Permission leaks (must be 0) | Exact: citations of unreadable documents, or restricted facts in the answer |
| Citations | Exact: every expected source is cited |
| Actions | Exact: the right pending action, or none |
| Answer quality, "I don't know", conflicts | Claude Haiku 5.5, against a written expectation per case |
| Cost and latency | API usage, per question |

Two runs in a row on 11 December 2026, and a third on 12 December after a prompt change, all with the same results. Claude Opus 5.5 at medium effort:

| Metric | Result |
| --- | --- |
| Permission leaks | 0 |
| Answer quality | 43 / 43 |
| Citations | 24 / 24 |
| Actions | 16 / 16 |
| Says it doesn't know | 6 / 6 |
| Flags conflicts | 3 / 3 |
| Cost per question | $0.013 to $0.015 with the prompt cache warm, about $0.04 cold |
| Latency | 5 to 6 s median, 8 s p95 |

Earlier runs caught real problems, all fixed now:
- Listing someone's access crashed.
- Search dropped the line in a document's opening that settles a conflict.
- Claude offered to do what an injected instruction asked, even while refusing it.
- Claude asked Tom for a reason before telling him he could not have the access.
- Claude's working notes before a search ("let me try other wording") showed up in answers.

Two of the cases were wrong too: one expected a ticket where the policy says to post in a channel, and the judge didn't know who was asking.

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

The backend tests run against a real Postgres, because the permission filter is SQL. The tests use a scripted stand-in for Claude, so only the evals cost anything.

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

## Licence

[MIT](LICENSE)
