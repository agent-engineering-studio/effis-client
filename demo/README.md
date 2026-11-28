# The demo

One page for one municipality: the burnt areas EFFIS mapped over the years,
and the official fire danger of today.

```bash
docker compose up     # http://localhost:3006
make demo             # the same, with uv
```

`api.py` is the server: a few URLs that ask the library, and the static page
in `web/` (HTML, CSS and one script, no build step). It computes nothing of
its own: every number on the page is one `effis_client.Facts` returned.

| URL | What it answers |
|---|---|
| `/api/config` | the municipality, from the environment |
| `/api/burnt` | `Facts.burnt_areas` of the municipality |
| `/api/perimeters` | its perimeters, as GeoJSON |
| `/api/danger` | `Facts.danger` at the configured point |
| `/api/fire?id=` | `Facts.fire_context_of` one fire |
| `/api/health` | the version |

It is narrow on purpose: no satellite hotspot, no risk for the place, no
alert. See `docs/riuso.md` for what stays with whoever publishes it.
