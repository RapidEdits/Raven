# Test fixtures

Deterministic local pages for the browser extractor and actions (milestone 2). They are offline fixtures:
results on them show the extractor and executor work, not that any real website works.

| Page | Exercises |
|---|---|
| `pages/form.html` | Label sources (for, wrapping, aria-label, placeholder), password and hidden-token filtering, select, checkbox, disabled button, fill → submit → verify |
| `pages/framework.html` | An input whose app state changes only through input events (React-style); proves fill updates state, not just an attribute |
| `pages/table.html` | 120-row table (truncation and `extract_table` paging), header detection without `<thead>`, empty cells |
| `pages/structure.html` | Open shadow DOM, same-origin and cross-origin iframes, canvas, `<details>`, `aria-expanded`, hidden and covered controls, virtualised list, modal dialog, replaced (stale) nodes, lazy loading on scroll, off-screen element |

The tests serve this folder on two loopback ports so the cross-origin iframe really is cross-origin
(`structure.html?xo=<second port>`).
