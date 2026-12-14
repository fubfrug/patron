# Phase workflow

> **Critical invariant:** agents never merge into `main`. A person tests each phase and merges
> the phase PR. Everything before that PR is automated.

This document tells the orchestrator and its agents how to build the v1 spec ([#1](https://github.com/fubfrug/patron/issues/1)) one phase at a time. It adapts the `implement-spec` skill: the skill's **integration branch** is the phase branch.

## Phases

Work on one phase at a time. Start a phase only after the previous phase PR has merged into `main` and the person has told the orchestrator to continue.

| Phase | Branch | Tickets |
|---|---|---|
| 1. Core | `phase-1-core` | #3 to #17 |
| 1b. Design language | `phase-1-design` | #68 and #69 |
| 2. Donations | `phase-2-donations` | #18 to #23 |
| 2b. Forms and Contact editing | `phase-2b-contact-editing` | #84 to #86, and #88 |
| 3. Donation Programs and the Renewal digest | `phase-3-donation-programs` | #24 to #30 |
| 4. REST API and ActBlue | `phase-4-actblue` | #31 to #38 |
| 5. Reporting | `phase-5-reporting` | #39 to #44 |
| 6. Square | `phase-6-square` | #45 and #46 |

Each ticket is a sub-issue of #1. Its blockers are GitHub's native issue dependencies.

## Branches

| Branch | Comes off | Merges into | Who merges |
|---|---|---|---|
| `phase-<k>-<name>` | `main` | `main` | The person |
| `issue-<n>-<slug>` | The phase branch | The phase branch | The orchestrator |
| `phase-<k>-hardening` | The phase branch | The phase branch | The orchestrator |

Squash-merge ticket and hardening PRs. Delete each ticket branch after it merges.

## Agents

| Role | Herdr name | Runs | Owns |
|---|---|---|---|
| Orchestrator | `orchestrate-phase-<k>` | Claude | The frontier, merges, closing issues, the phase hand-off |
| Implementer | `impl-issue-<n>` | Claude | One ticket, from first test to open PR |
| Reviewer | `review-issue-<n>` | Codex (`reviewer` template) | Review rounds for one ticket |
| Hardener | `harden-phase-<k>` | Claude | The hardening branch |
| Hardening reviewer | `review-phase-<k>` | Codex (`reviewer` template) | Review rounds for the whole phase |

Run implementers and the hardener as Herdr agents (`hc run --bg --name <name> claude "<task>"`), not as in-process subagents. Each one starts its own Codex reviewer, and a reviewer reports to its parent terminal with `hc send`. Read `hc --skill` before you start an agent.

Run at most five implementers at once.

## Orchestrator steps

1. Create the phase branch from `main` and push it.
2. Find the frontier: open tickets in the phase with no open blocker and no assignee.
3. For each frontier ticket, up to five implementers at once, assign the ticket to `@me` and start `impl-issue-<n>`. Give the implementer a context pointer to this document's [implementer steps](#implementer-steps), the ticket number, and the phase branch. Keep the task message short. The ticket and the spec carry the detail.
4. When an implementer reports its PR, check that the PR's branch contains the phase branch tip. Run `git fetch`, then `git merge-base --is-ancestor origin/phase-<k>-<name> origin/issue-<n>-<slug>`. Exit code 0 means the branch contains the tip.
   - If the branch is behind, send the PR back to its implementer. The implementer merges the tip, keeps a single leaf migration, runs the [implementer step 4](#implementer-steps) checks again, and pushes.
   - When the branch contains the tip, wait for CI to pass on its latest push. Then squash-merge the PR into the phase branch.

   Each merge into the phase branch leaves every other open PR behind the tip, sometimes with conflicting migrations. CI does not rerun on those PRs, so their passing checks are out of date.
5. Close the ticket with a comment that links the merged PR. GitHub does not auto-close an issue when a PR merges into a branch other than `main`, and an open blocker keeps the next tickets blocked.
6. Remove the implementer's worktree and end its Herdr terminal.
7. Repeat from step 2 until every ticket in the phase is closed.
8. Start `harden-phase-<k>` with a pointer to the [hardener steps](#hardener-steps).
9. When the hardening PR merges, follow the [hand-off steps](#hand-off-steps).

## Implementer steps

1. Create a worktree outside the repo, at `../CRM-worktrees/issue-<n>`, on a new branch `issue-<n>-<slug>` from the tip of the phase branch. Confirm that the base is the phase branch tip.
2. Read the ticket, the spec (#1), [GLOSSARY.md](../../GLOSSARY.md), and the ADRs that touch the ticket's area.
3. Build the ticket with the `tdd` skill. Done means every acceptance criterion has a passing test or a check you ran.
4. Run the full test suite, ruff, and `import-linter`. All three pass.
5. Run `/simplify`, then run the step 4 checks again.
6. Run the [Codex review loop](#codex-review-loop) against the phase branch, for at most five rounds.
7. If a disagreement is still open after round five, [defer it to hardening](#deferred-disagreements).
8. Merge the phase branch tip into the ticket branch, and run the step 4 checks again.
9. Push the branch. Open a PR to the phase branch whose body starts with `Part of #<n>`. Use `Part of`, not `Closes`, because the orchestrator closes the issue.
10. Report the PR URL to the orchestrator with `hc send`, then stop.

## Codex review loop

The implementer and the hardener run the same loop. Only the scope and the round limit differ.

1. Start the reviewer: `hc run --bg --name review-issue-<n> --cwd <worktree> reviewer "<task>"`. The task names the base branch, the issue number, the findings file, your terminal ID as the parent, and the blocking definition below.
2. Wait for the report with `hc wait`. Read the findings file.
3. For each `blocker`, fix it, or answer it with a concrete reason it is wrong.
4. Send the next round to the same reviewer with `hc send`, listing each fix and each answer. Reusing the reviewer keeps the earlier rounds in its context.
5. The loop ends when the reviewer reports no blockers and accepts every answer.

Write findings to `../CRM-worktrees/reviews/<branch>-round-<r>.md`.

### What counts as blocking

Tell the reviewer to mark these as `blocker`, and only these:

- correctness bugs
- breaks of an accepted ADR, `CLAUDE.md`, or `CONTRIBUTING.md`
- security problems
- missing tests for logic where a bug causes real harm: money, Memberships, matching and merging, Permissions, and compliance exports

Style points are `nit` and never block.

### Deferred disagreements

If a ticket's loop ends after five rounds with a blocker still in dispute:

1. Add a comment to the ticket under the heading `Deferred to hardening`. Give the finding, the reviewer's position, and your position.
2. Add the `hardening-note` label to the ticket.
3. Continue with the implementer steps. A deferred disagreement does not stop the merge.

## Hardener steps

1. Create a worktree on `phase-<k>-hardening` from the tip of the phase branch.
2. Read every `Deferred to hardening` comment on the phase's tickets with the `hardening-note` label.
3. Run `/simplify` on the phase's whole diff against `main`. Run the full test suite, ruff, and `import-linter`.
4. Run the [Codex review loop](#codex-review-loop) against `main`, starting `review-phase-<k>`. Give the reviewer the deferred disagreements to settle in round one.
5. Continue until the reviewer reports no blockers and accepts every answer. If the reviewer and you still disagree after five rounds, stop. Send the person a push notification that names the disagreement.
6. Push the branch, open a PR to the phase branch, and report it to the orchestrator. The orchestrator merges it once CI passes.

## Hand-off steps

1. Open a PR from the phase branch to `main`. The body lists the phase's tickets and gives a test plan built from their acceptance criteria.
2. If the phase has anything a person can open or click, start the stack locally from a worktree on the phase branch with `docker compose up -d`. Load demo data if the phase provides it.
3. Add an "Access the test stack" section to the PR body. Give the URL, a test login, the commands to stop and restart the stack, and any fake service the phase uses in place of a real one.
4. Send a push notification with the PR link.
5. Stop. The person tests the phase and merges the PR.
