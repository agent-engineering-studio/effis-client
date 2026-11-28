"""The figures of the article on effis-client, in Italian and in English.

    uv run --all-extras --group examples python docs/scripts/render_blog_images.py

They read the live EFFIS service: a new run gives the numbers of that day.
The ones in the repository were drawn on 2026-11-28.
"""

from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path

import httpx
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

import effis_client as effis

OUT = Path(__file__).parent.parent / "images" / "blog"
BOX = (15.3, 39.9, 16.9, 41.2)
FIRE = "740998"
COLOURS = {
    "Low": "#4f9d4f",
    "Moderate": "#e0c400",
    "High": "#f08c00",
    "Very High": "#d9364f",
    "Extreme": "#8b1a2b",
    "Very Extreme": "#3d0c14",
}
CLASSES_IT = {
    "Low": "basso",
    "Moderate": "moderato",
    "High": "alto",
    "Very High": "molto alto",
    "Extreme": "estremo",
    "Very Extreme": "molto estremo",
}
TEXT = {
    "it": {
        "layers": "Lo stesso riquadro, due elenchi: ettari bruciati per anno",
        "ha": "ettari",
        "absent": "assente",
        "context": "Gli otto giorni prima dell'incendio del 13 settembre 2026 a Matera",
        "fire": "giorno\ndell'incendio",
        "years": "Matera: ettari bruciati per anno, come li elenca EFFIS",
        "none": "nessuno\nin elenco",
        "source": "Dati: EFFIS, Copernicus EMS, CC BY 4.0. Letti il 28 novembre 2026.",
    },
    "en": {
        "layers": "The same box, two lists: burnt hectares per year",
        "ha": "hectares",
        "absent": "absent",
        "context": "The eight days to the fire of 13 September 2026 at Matera",
        "fire": "day of\nthe fire",
        "years": "Matera: burnt hectares per year, as EFFIS lists them",
        "none": "none\nlisted",
        "source": "Data: EFFIS, Copernicus EMS, CC BY 4.0. Read on 28 November 2026.",
    },
}


def save(fig: plt.Figure, name: str, lang: str) -> None:
    fig.text(0.01, -0.05, TEXT[lang]["source"], fontsize=7, color="grey")
    fig.savefig(OUT / f"{name}-{lang}.png", dpi=160, bbox_inches="tight")
    plt.close(fig)
    print(OUT / f"{name}-{lang}.png")


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    ever = {"start": date(2000, 1, 1), "end": date.today()}
    async with httpx.AsyncClient(timeout=120) as client:
        nrt = await effis.fetch_perimeters(client, BOX, **ever)
        modis = await effis.fetch_perimeters(
            client, BOX, url=effis.EFFIS_WFS_URL, layer=effis.MODIS_LAYER, **ever
        )
        matera = await effis.fetch_where(client, {"COMMUNE": "Matera"})
        sheet = await effis.Facts(client).fire_context_of(FIRE)

    a, b = effis.burnt_by_year(nrt.features), effis.burnt_by_year(modis.features)
    totals = effis.burnt_by_year(matera.features)
    for lang, text in TEXT.items():
        years = sorted(set(a) | set(b))
        fig, ax = plt.subplots(figsize=(9, 3.6))
        ax.bar(
            [y - 0.2 for y in years],
            [a[y].area_ha if y in a else 0 for y in years],
            width=0.4,
            color="#5c6f82",
            label="nrt.ba.poly",
        )
        ax.bar(
            [y + 0.2 for y in years],
            [b[y].area_ha if y in b else 0 for y in years],
            width=0.4,
            color="#b3541e",
            label="ms:modis.ba.poly",
        )
        for y in years:
            if y not in b:
                ax.text(
                    y + 0.2, 600, text["absent"], rotation=90, ha="center", fontsize=7, color="grey"
                )
        ax.set_xticks(years)
        ax.set_ylabel(text["ha"])
        ax.set_title(text["layers"])
        ax.legend()
        save(fig, "due-layer", lang)

        fig, ax = plt.subplots(figsize=(8, 3.4))
        days = sheet["days"]
        labels = [d["day"][8:] + "/09" for d in days]
        labels[-1] += "\n" + text["fire"]
        ax.bar(
            labels,
            [d["fwi"] or 0 for d in days],
            color=[COLOURS.get(d["class"], "lightgrey") for d in days],
        )
        for x, d in enumerate(days):
            label = CLASSES_IT[d["class"]] if lang == "it" else d["class"].lower()
            ax.text(x, d["fwi"] + 1, f"{d['fwi']}\n{label}", ha="center", fontsize=8)
        ax.set_ylim(0, 72)
        ax.set_ylabel("FWI")
        ax.set_title(text["context"])
        save(fig, "contesto-incendio", lang)

        span = range(effis.MODIS_FIRST_YEAR, date.today().year + 1)
        fig, ax = plt.subplots(figsize=(8, 3.2))
        ax.bar(
            [y for y in span if y in totals],
            [totals[y].area_ha for y in span if y in totals],
            color="#b3541e",
        )
        for y in span:
            if y in totals:
                ax.text(
                    y, totals[y].area_ha + 2, f"{totals[y].area_ha:.0f}", ha="center", fontsize=8
                )
            else:
                ax.text(y, 2, text["none"], ha="center", va="bottom", fontsize=7, color="grey")
        ax.set_xticks(list(span))
        ax.set_ylabel(text["ha"])
        ax.set_title(text["years"])
        save(fig, "matera-anni", lang)


if __name__ == "__main__":
    asyncio.run(main())
