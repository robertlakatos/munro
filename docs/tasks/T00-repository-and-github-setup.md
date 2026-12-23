# T00 – Repository and GitHub setup

**Goal:** a GitHub repository where every task is an issue on a project board, CI runs on every pull request, and the starter kit is the first commit.
**Depends on:** –  **Labels:** `infra`

## Steps
1. Check prerequisites: `git`, `gh` (logged in: `gh auth status`), `uv`. If `gh` lacks the `project` scope, ask the user to run `gh auth refresh -s project`.
2. Ask the user for the repository owner (user or organisation) and visibility (default: private, name `munro`). Do not create anything before the answer.
3. `git init -b main`, add a `.gitignore` (Python, uv, colcon `build/ install/ log/`, Lean `.lake/`, `*.h5` outside `tests/golden/` and `physics/reference/`), `.gitattributes` (`*.glb *.stl *.h5 *.usdc binary`; consider Git LFS for files > 5 MB and ask before enabling it).
4. Add `README.md` (one-screen overview, links to CLAUDE.md, spec, STATUS), `docs/STATUS.md` (already present), `QUESTIONS.md`, `LICENSE` placeholder (ask the user; until then "All rights reserved").
5. Add `.github/pull_request_template.md` (summary, `Closes #`, acceptance checklist, verification commands and output, open questions) and an issue template `task.md`.
6. Add `.github/workflows/ci.yml` with a single job that for now checks: no `sorry`/`admit` in `formal/` (passes trivially), Markdown links resolve, and the repository layout. Later tasks extend this workflow.
7. Create the repository with `gh repo create`, push `main`.
8. Create labels: `task`, `infra`, `formal`, `core`, `scene`, `emulator`, `ros2`, `planner`, `physics`, `isaac`, `docs`, `question`, `blocked`.
9. Create milestone `M1 – Emulator in the loop`.
10. Create one issue per task card T01–T12: title `TNN: <card title>`, body = card text, labels, milestone. Record the issue numbers in `docs/STATUS.md`. Encode dependencies as a task list in each issue body ("Depends on #…").
11. Create a GitHub Project (v2) "Munro" with Status Todo / In progress / In review / Done, add all issues as Todo.
12. If the plan allows it, protect `main` (PR required, CI must pass). If not available, note it in `QUESTIONS.md`.

## Acceptance criteria
- [ ] Repository exists, `main` contains the starter kit and the files above.
- [ ] Issues T01–T12 exist with labels and milestone; numbers are in `docs/STATUS.md`.
- [ ] Project board shows all issues.
- [ ] CI runs green on a test PR (this task's own PR, branch `task/T00-repo-setup`).

## Verification
`gh repo view`, `gh issue list --milestone "M1 – Emulator in the loop"`, `gh project item-list <n> --owner <owner>`, `gh run list --limit 3`.
