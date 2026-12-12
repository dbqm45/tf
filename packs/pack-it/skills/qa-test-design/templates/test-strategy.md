---
artifact: test-strategy
phase: plan
status: draft
version: 1
author: <agent>
created: <YYYY-MM-DD>
updated: <YYYY-MM-DD>
inputs: [docs/project/03-requirements/requirements.md]
---

# Project test strategy

## TL;DR
<!-- 3–5 sentences: the test base profile, the top 3 risks, the current phase, the next gate. -->

## Inputs
- Test base profile: `none` | `sparse` | `substantial` — <the reason in one sentence>
- Hot spots (git, last 30 days, scope accepted by the human): <directory — number of commits> | skipped (< 5 commits)
- Interview: Q1 … · Q2 … · Q3 … · Q4 … · Q5 …

## Risk map
| # | Risk (failure scenario) | Impact | Probability | Source (no file:line) |
|---|---|---|---|---|
| 1 | | high/medium/low | high/medium/low | |

Monitoring instead of a test: <risks with high impact × low probability>
Review results: <removed or rephrased risks>

## Risk response
| Risk | What proves the protection | Assumption to challenge | Context to establish in the code | Cheapest layer (hypothesis) | Anti-pattern |
|---|---|---|---|---|---|
| #1 | | | | | |

## Rollout phases
| # | Phase | What protection it proves | Risks | Kinds of tests | State | Change folder |
|---|---|---|---|---|---|---|
| 1 | | | #1 | | not started | |
<!-- States: not started → open → researched → planned → in progress → done -->

## Quality gates
| Gate | Layer (edit / commit / push / CI) | Required from | What it catches |
|---|---|---|---|
| | | from phase N | |

## Recipes
- Unit tests: TBD — phase N (protects against <behaviour>)
- Integration tests: TBD — phase N
- E2E: TBD — phase N

## What we knowingly do not test
| What | Reason | When to reassess |
|---|---|---|

## Freshness
- Strategy review: <YYYY-MM-DD>
- Tools and versions (checked: <YYYY-MM-DD>):

## Handoff
<!-- What the next phase/person must know; open questions for the human. -->
