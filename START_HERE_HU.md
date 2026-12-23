# Indítás (magyar útmutató)

1. Telepítsd: Visual Studio Code, a Claude Code bővítmény, Git, GitHub CLI (`gh`), `uv`. Jelentkezz be: `gh auth login`, majd `gh auth refresh -s project` (a projekttáblához).
2. Csomagold ki ezt a mappát oda, ahol a repót szeretnéd, és nyisd meg VS Code-ban.
3. Indítsd el a Claude Code-ot ebben a mappában, és másold be a `KICKOFF_PROMPT.md` tartalmát.
4. A Claude elolvassa a `CLAUDE.md`-t, megkérdezi a GitHub-tulajdonost és a láthatóságot, létrehozza a repót, a címkéket, a mérföldkövet, a T01–T12 issue-kat és a projekttáblát.
5. Utána minden feladatot így indíts: `/next-task`, és ha kész: `/finish-task`. Minden feladat egy pull request; te hagyod jóvá és te mergeled.
6. Haladás: GitHub projekttábla és `docs/STATUS.md`. Nyitott kérdések: `QUESTIONS.md`.
