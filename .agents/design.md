# Design Spec

Rules for UI work. This is a learning project, so the spec is intentionally small: it
describes what exists and prevents drift. Update it when introducing a new pattern.

## Principles

1. Simple server-rendered pages; no JavaScript when HTML is enough.
2. Consistency: reuse existing templates, tokens and classes before adding new ones.
3. Accessible by default: semantic HTML, labels on inputs, alt text on images.

## Styling

- Single stylesheet: `pages/static/pages/style.css`.
- Colors, fonts and spacing come from the CSS variables in `:root`
  (`--primary-color`, `--text-color`, `--bg-color`, `--font-main`, `--spacing-md`, ...). Add a variable instead of hardcoding a new value.
- Page width is capped at 900px and centered by `body`.
- Use rem/variables for spacing; avoid one-off pixel values.

## Templates

- Every page extends `pages/base.html` and fills its blocks.
- Forms: visible `<label>` per field, field errors shown next to the field, `{% csrf_token %}` always.
- Links use `{% url %}`, never hardcoded paths.

## TypeScript UI

- Progressive enhancement: the page must still work without the script where possible.
- Show failures to the user (message in the page), never only in the console.
- Escape or use `textContent` for user-provided data; do not inject it with `innerHTML`.

## Accessibility

- One `<h1>` per page, headings in order.
- Interactive elements are real `<button>`/`<a>`, keyboard reachable.
- Text contrast of at least 4.5:1 (check when changing colors).
