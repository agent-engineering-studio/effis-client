# Notebooks

Four notebooks that tell what `effis-client` does. Each one is saved **with
its results**: read it here like an article, or run it. They read the live
EFFIS service, so a new run gives the numbers of that day.

1. [The burnt areas of a municipality](01_burnt_areas_of_a_municipality.ipynb): Matera by name, hectares per year, the perimeters on a map.
2. [The official fire danger, today and over a season](02_official_fire_danger.ipynb): the six classes, a day that is not there, the 2026 season.
3. [The context of a fire](03_fire_context.ipynb): one fire and the eight days that led to it; a text checked against the sheet.
4. [How much to trust the list](04_how_much_to_trust.ipynb): the two burnt-area layers on one box, and how little they agree.

```bash
uv sync --all-extras --group examples
make lab          # JupyterLab on http://localhost:8884
make notebooks    # run them all again and save the results
docker compose --profile notebooks up notebooks    # the same, with Docker
```

Notebook 2 makes about 60 requests, notebook 3 about 45: allow a minute each.
