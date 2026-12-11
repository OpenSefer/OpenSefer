# Fonts

Two families, the same ones used in the design mockups:

- **Frank Ruhl Libre** — display type and all Hebrew. Weights 400, 500, 700, 900.
- **EB Garamond** — English reading text. Weights 400, 500, 600, plus italic 400.

## Loading (as in the mockups)

```html
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=EB+Garamond:ital,wght@0,400;0,500;0,600;1,400&family=Frank+Ruhl+Libre:wght@400;500;700;900&display=swap" rel="stylesheet">
```

The mockups (`picker2.html`) carry the stylesheet link without the
preconnect hints; the hints above are the standard addition for a
production page and change nothing visually.

## Notes

- Frank Ruhl Libre ships a Hebrew subset; Google Fonts serves it
  automatically via `unicode-range`, so Hebrew segments cost no extra
  payload on English-only pages.
- Both families are open licensed (OFL). For production, prefer
  self-hosting the woff2 files next to `otzar.css` over hot-linking
  Google Fonts: one less third-party dependency, and the reader keeps
  its type if the CDN is unreachable. The CSS in `otzar.css` names the
  families only, so the loading route can change without touching it.
- Fallback is plain `serif` everywhere; nothing in the theme depends on
  a specific webfont having loaded.
