# Architecture

## Overview

`django-site`: a Django learning project. Server-rendered pages, a blog with comments,
user accounts (allauth, GitHub OAuth), two JSON APIs (hand-written and DRF), and a small
TypeScript layer bundled with esbuild. SQLite database, no deployment setup yet.

## Components

```
Browser
  ├── HTML pages  → Django views + templates (pages/, blog/, accounts/)
  ├── TypeScript  → pages/static/pages/ts/ → esbuild → pages/static/pages/js/main.js
  └── JSON APIs   → /api/* (hand-written, blog/api.py), /drf/* (DRF, blog/drf_views.py)

Django (mysite/)  settings, root urls, wsgi/asgi
SQLite            db.sqlite3 (untracked, recreate with `migrate`)
OpenAPI           drf-spectacular → /api/schema/, /api/swagger/ (schema.yaml is generated)
```

## Apps

| App | Responsibility |
|---|---|
| `pages` | Static-ish pages (home, about, greet, projects, guestbook, API demo, blog browser), `base.html` layout, CSS, TypeScript |
| `blog` | Models `Category`, `Post`, `Comment`; HTML views and forms; both APIs |
| `accounts` | Registration, profile; login/logout via django-allauth |

## Data model

```
Category(name, slug unique)
  └── Post(title, slug unique, body, pub_date, view_count, category → SET_NULL)
        └── Comment(post → CASCADE, author, email, body, created, active)
```

`Post` is ordered newest first; `Comment` oldest first. Users are Django's built-in `User`.

## URL map

| Prefix | Included from | Notes |
|---|---|---|
| `/`, `/about/`, `/greet/<name>/`, `/projects/`, `/guestbook/`, `/api_demo/`, `/browse/` | `pages.urls` | |
| `/blog/` | `blog.urls` (`app_name="blog"`) | `post/<slug>/`, `category/<slug>/`, `new/` |
| `/accounts/` | `accounts.urls` | includes `allauth.urls`, plus `register/`, `profile/` |
| `/api/` | `blog.api_urls` | hand-written, ids are ints |
| `/drf/` | `blog.drf_urls` | `PostViewSet`, `IsAuthenticatedOrReadOnly` |
| `/api/schema/`, `/api/swagger/` | `mysite.urls` | OpenAPI |
| `/admin/`, `/__debug__/` | | debug toolbar only when `DEBUG` |

## Key decisions

| Decision | Choice |
|---|---|
| Auth | django-allauth; GitHub OAuth keys from `.env` |
| APIs | Hand-written views (learning) alongside DRF; both expose posts |
| Front-end | Server-rendered templates; TypeScript only for interactive bits, bundled by esbuild |
| Python deps | `uv` with `pyproject.toml` / `uv.lock` |

## Software factory

Agents run Claude Code in the agent image (`Dockerfile`, published to GHCR by
`.github/workflows/agent-image.yml`) on GitHub-hosted runners.

```
Discord conversation ──agent_discord_clarifier──▶ GitHub issue
human adds `agent-ready`
  ▶ .github/workflows/agent_implementation_planner.yml
      run_agent.py: docker run agent image, repo mounted read-only at /workspace,
                    tools Read/Grep/Glob, system prompt agent_implementation_planner.md,
                    issue title + body as input → text: TYPE + PLAN
      apply_implementation_plan.py: replace/append "### Implementation Plan (AI generated)"
                    in the issue body; labels bug|feature + planned, removes agent-ready
      on failure: comment on the issue with a link to the run
```

| Path | Contents |
|---|---|
| `.software_factory/agents/system_prompts/agent_<role>.md` | One system prompt per agent role |
| `.software_factory/scripts/run_agent.py` | Generic runner: issue → agent container → text output |
| `.software_factory/scripts/apply_*.py` | Deterministic steps that act on an agent's output |
| `docker/managed-settings.json` | Claude Code permission rules baked into the image |

Rules: agents get no GitHub token and only the tools they need; scripts do every GitHub write.
Label lifecycle: `agent-ready` (approved) → `planned` (+ `bug` or `feature`).

## Known risks

- `settings.py` has `DEBUG = True` and a development `SECRET_KEY`: not deployable as is.
- `debug_toolbar` is in `INSTALLED_APPS` and middleware unconditionally.
