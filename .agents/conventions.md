# Conventions

Short rules with examples. Read before writing code.

## Commands

| What | Command |
|---|---|
| Install | `uv sync` and `npm install` |
| System check | `python manage.py check` |
| Migrations check | `python manage.py makemigrations --check --dry-run` |
| Tests | `python manage.py test` |
| TypeScript | `npm run build` (type-check + bundle) |

Run check, migrations check and tests before finishing a change.

## Python / Django

- Models in `models.py`; any model change needs a committed migration.
- Views stay thin: query, build context, render or redirect. Validation goes in forms/serializers.
- Use `select_related`/`prefetch_related` when a template reads a relation in a loop.
- Increment counters with `F()` in `update()`, not `obj.x += 1; save()`.
- After a successful POST, redirect (Post/Redirect/Get).
- Name URLs and use `{% url 'blog:post_detail' slug=... %}`; apps with `app_name` use the namespace.
- Protected pages use `@login_required`; every POST form has `{% csrf_token %}`.
- Never commit secrets; read them from environment (`.env`, see `.env.example`).

## APIs

- New JSON endpoints go through DRF (`serializers.py`, `drf_views.py`), not hand-written views.
- Set explicit permission classes. Writes require authentication.
- Regenerate `schema.yaml` when the API changes: `python manage.py spectacular --file schema.yaml`.

## Templates

- Extend `pages/base.html`; templates live in `<app>/templates/<app>/`.
- No inline `<style>`; styles go in `pages/static/pages/style.css`.

## TypeScript

- Sources in `pages/static/pages/ts/`; `strict` mode, no `any`.
- API calls go through the helper in `api.ts` (adds the CSRF token, returns a `Result<T>`).
- `pages/static/pages/js/` is build output and is not committed.

## Testing

- Django `TestCase`, in the app's `tests.py` (split into a `tests/` package if it grows).
- Test observable behavior: status codes, templates used, context, response body.
- Use the real test database; do not mock the ORM. Fake only network and external services (GitHub OAuth).
- Name tests `test_<behavior>`; when an issue has numbered acceptance criteria, add the suffix `_ac<n>`.
- Tests must be deterministic: no sleeping, no network.

## Git

- Small, focused changes; no unrelated refactors.
- Reference the issue in the PR (`Closes #N`).
