# Development

```sh
uv sync
uv run patchright install --no-shell chromium
uv run pytest -q
uv run ruff check
```

The web page is in `web/` and needs Node 24 (`web/.nvmrc`). It is built into `src/antar/ui_static/`, which is not in git but is part of the released package:

```sh
npm --prefix web ci
npm --prefix web test
npm --prefix web run build   # add "-- --watch" while working, and refresh the page of `antar ui`
```

Tests use fake services only. Checks with real accounts are in the [smoke test](smoke-test.md).

## Docs

This site is built with [MkDocs Material](https://squidfunk.github.io/mkdocs-material/) from `docs/` and published to GitHub Pages on every push to `main`. Preview it locally:

```sh
uv run --with mkdocs-material mkdocs serve
```

## Licence

MIT, except `src/antar/linkedin.py`, which is modified from [mcp-server-linkedin](https://github.com/stickerdaniel/linkedin-mcp-server) by Daniel Sticker under Apache-2.0. See `NOTICE`.
