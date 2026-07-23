# Agent Instructions

This repository is a stock analysis system comprising a Python backend, a Vite frontend, and an Electron desktop app. 

## 🏗️ Architecture & Boundaries
* **Backend**: `src/` (core logic), `data_provider/` (data source fallbacks), `api/`, `bot/`.
  * CLI entrypoint: `main.py`
  * API entrypoint: `server.py` (FastAPI)
* **Web Frontend**: `apps/dsa-web/`
* **Desktop Client**: `apps/dsa-desktop/` (Electron, depends on Web build)
* **Pipelines & Automation**: `scripts/` and `.github/workflows/`

## 🧪 Verification Commands
Always verify your changes before finishing a task:
* **Backend Local Check**: `./scripts/ci_gate.sh` (Runs fast syntax and flake8 checks)
* **Backend Tests**: `venv/bin/python -m pytest -m "not network"` (use `venv/bin/python` if `python` is not in path)
* **Web Build**: `cd apps/dsa-web && npm ci && npm run lint && npm run build`
* **Desktop Build**: Requires web build first, then `cd apps/dsa-desktop && npm install && npm run build`

## ⚠️ Repo-Specific Quirks & Rules
* **Data Providers (`data_provider/`)**: Relies heavily on fallback logic. Never fail-fast on a single data source failure. Ensure graceful degradation is implemented.
* **CHANGELOG Updates**: When modifying user-facing features, update `docs/CHANGELOG.md` under the `[Unreleased]` section. Use a flat list with exact Chinese prefixes: `- [新功能|改进|修复|文档|测试|chore] Description`. Do not add new subheadings.
* **Config Changes**: Any new configuration variables MUST be added to `.env.example`.
* **Prompt Changes**: If you modify `src/services/image_stock_extractor.py`, include the full new prompt in the PR description.
* **Release Triggers**: Automated version tags are opt-in. A release is only triggered if the commit title contains `#patch`, `#minor`, or `#major`.
* **Visual Evidence**: Do NOT commit screenshots/images to the repo. Attach them only to PR descriptions or issues.
* **Documentation**: Avoid expanding `README.md`. Place detailed documentation in `docs/`.

## 🤖 AI Meta-Rules
* This `AGENTS.md` is the single source of truth for agent instructions. `CLAUDE.md` must remain a symlink to this file.
* If you modify `AGENTS.md` or any AI instruction files, you MUST run `venv/bin/python scripts/check_ai_assets.py` to verify consistency.
* Commit messages should be in English. Do not add `Co-Authored-By` footers or AI prefixes (e.g., `[codex]`, `AI:`).
