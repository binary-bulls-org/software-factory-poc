# Quality Grades

Initial assessment by inspection (tests were not run when this was written). Update after
significant changes.

## Grading scale

- **A** well-tested, clean patterns, no known issues
- **B** functional, minor test gaps
- **C** works but needs attention: missing tests, unclear patterns
- **D** significant issues: bugs, no tests
- **-** not implemented

## Current grades

| Domain | Grade | Notes |
|---|---|---|
| Pages | C | 5 tests in `pages/tests.py` (home, about, greet, projects search). Guestbook, API demo and blog browser untested. |
| Blog (HTML) | D | Models, views, forms exist; `blog/tests.py` is empty. |
| Blog APIs | D | Hand-written and DRF APIs have no tests. `schema.yaml` generated. |
| Accounts | D | Register/profile/allauth wiring; `accounts/tests.py` is empty. |
| TypeScript | C | `npm run build` type-checks (strict). No automated tests. |
| Config / security | D | `DEBUG = True`, dev `SECRET_KEY`, debug toolbar always enabled. |
| CI / tooling | - | No CI, no linter configured. |

## Known gaps

- No tests for blog, APIs and accounts.
- No linter/formatter configuration (e.g. ruff).
- Settings not ready for deployment (see `architecture.md`, Known risks).

## History

| Date | Change |
|---|---|
| 2026-11-28 | Initial assessment |
