# Archivo de PhysiClaw / PhysiClaw archive

Esta carpeta conserva la documentación del proyecto de origen. Para operar Entity en Alfonsito, consultá la [guía de operaciones](../guides/operaciones.md#español).

This directory preserves documentation from the upstream project. For instructions on operating Entity on Alfonsito, see the [operations guide](../guides/operaciones.md#english). The original site used the [PhysiClaw docs renderer](https://github.com/physiclaw/docs-site).

## Authoring

- **One file per page**, `.md` for prose or `.mdx` when you use a component.
- **Bilingual by suffix:** `intro.mdx` is English (the source of truth); `intro.zh.mdx` is
  its 简体中文 translation. Every page **must** ship both files: the renderer
  silently falls back to English when `.zh` is missing, so the pair is
  enforced by this repo's test suite, not the site build.
- **Frontmatter is just `title` + `description`:**
  ```mdx
  ---
  title: Quickstart
  description: Get the server talking to your agent in ten minutes.
  ---
  ```
- **No `import` statements.** Write callouts as directives (`:::note`, `:::tip[Title]`,
  `:::caution`, `:::danger`) and components ([Card, CardGrid, Steps, Tabs, FileTree,
  LinkCard, Badge, …](https://starlight.astro.build/components/)) as bare tags. The
  renderer injects imports during the build.

## Navigation: `docs.json`

The sidebar is defined in [`docs.json`](./docs.json) (validated against
[`docs.schema.json`](./docs.schema.json)). Each section lists its pages **in order**, by
slug (the path under `docs/`, no extension):

```json
{
  "label": "Start",
  "translations": { "zh-CN": "开始" },
  "items": ["start/introduction", "start/installation", "start/quickstart"]
}
```

To **add a page**: create `docs/<section>/<name>.mdx` and its `.zh.mdx` translation, then add
its slug to the right section's `items` in `docs.json`. To **reorder**, move the slug. The
build fails fast on an unknown/duplicate slug or a page missing its English source, and
warns about any page not listed in a section.

> Note: the repo ignores `*.png` / `*.jpg`. If a doc needs an image, add an exception in
> `.gitignore` (e.g. `!docs/**/*.png`) so it isn't dropped.
