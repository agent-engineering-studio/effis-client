// The page asks the API of the demo (demo/api.py) and writes what it answers.
// It computes nothing: every number here is one the library gave.

const CLASSES = {
  "Low": "Basso", "Moderate": "Moderato", "High": "Alto",
  "Very High": "Molto alto", "Extreme": "Estremo", "Very Extreme": "Molto estremo",
};
const COVER = {
  broadleaved_forest: "bosco di latifoglie", coniferous_forest: "bosco di conifere",
  mixed_forest: "bosco misto", sclerophyllous: "macchia", transitional: "arbusteto e bosco rado",
  other_natural: "altra vegetazione naturale", agriculture: "aree agricole",
  artificial: "aree artificiali", other: "altro",
};
const day = (iso) => new Date(iso + "T00:00:00Z").toLocaleDateString("it-IT", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
const number = (n) => n.toLocaleString("it-IT");
const $ = (id) => document.getElementById(id);

async function ask(path) {
  const response = await fetch(path);
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || response.statusText);
  return body;
}

function fail(error) {
  $("error").textContent = "EFFIS non ha risposto, o ha rifiutato la domanda: " + error.message;
  $("error").classList.remove("d-none");
}

function cover(shares) {
  const parts = Object.entries(shares || {}).sort((a, b) => b[1] - a[1]).slice(0, 3)
    .map(([name, pct]) => `${COVER[name] || name} ${number(pct)}%`);
  return parts.length ? parts.join(", ") : "non indicato";
}

function showDanger(answer) {
  $("danger").innerHTML = "";
  for (const d of answer.days) {
    const col = document.createElement("div");
    col.className = "col-md-4";
    const known = d.fwi !== null;
    col.innerHTML = `<div class="danger-card" data-class="${known ? d.class : ""}">
      <div class="small text-secondary">${day(d.day)}</div>
      <div class="value">${known ? CLASSES[d.class] : "Non disponibile"}</div>
      <div class="small">${known ? "Indice FWI " + number(d.fwi) : (d.on_land === false ? "Il punto cade sul mare nella mappa EFFIS" : "EFFIS non ha ancora la mappa di questo giorno")}</div>
    </div>`;
    $("danger").append(col);
  }
  $("danger-source").textContent = `Layer ${answer.source.layer}, letto il ${answer.source.read_at} (UTC). È un calcolo su una previsione meteo, e viene rivisto.`;
}

function showYears(answer) {
  const place = answer.place.municipality;
  if (!answer.fires) {
    $("summary").textContent = `EFFIS non elenca incendi a ${place}. Non è la prova che non ce ne siano stati: gli incendi piccoli mancano, e il nome deve essere scritto come lo scrive EFFIS.`;
    return;
  }
  $("summary").textContent = `EFFIS elenca ${number(answer.fires)} incendi a ${place}, ${number(answer.area_ha)} ettari in tutto.`;
  const byYear = Object.fromEntries(answer.years.map((y) => [y.year, y]));
  const first = Math.min(answer.source.layer_first_year, answer.years[0].year), last = new Date().getUTCFullYear();
  const top = Math.max(...answer.years.map((y) => y.area_ha));
  $("years").innerHTML = "";
  for (let year = first; year <= last; year++) {
    const y = byYear[year];
    const bar = document.createElement("div");
    bar.className = "bar" + (y ? "" : " none");
    bar.title = y ? `${year}: ${y.fires} incendi, ${number(y.area_ha)} ha` : `${year}: nessun incendio nell'elenco`;
    bar.innerHTML = `<span class="ha">${y ? number(y.area_ha) : ""}</span><div style="height:${y ? Math.max(2, 100 * y.area_ha / top) : 0}%"></div><span>${year}</span>`;
    $("years").append(bar);
  }
}

function showFires(answer) {
  $("fires").innerHTML = "";
  for (const fire of [...answer.list].reverse()) {
    const row = document.createElement("tr");
    row.innerHTML = `<td>${fire.day ? day(fire.day) : "data non indicata"}</td>
      <td class="text-end">${fire.area_ha === null ? "—" : number(fire.area_ha)}</td>
      <td class="small">${cover(fire.land_cover_pct)}</td>
      <td class="text-end"><button class="btn btn-outline-primary btn-xs" data-fire="${fire.id}">I giorni prima</button></td>`;
    $("fires").append(row);
  }
  $("fires").addEventListener("click", (event) => {
    const id = event.target.dataset.fire;
    if (id) showContext(id);
  });
}

async function showContext(id) {
  const box = $("context");
  box.classList.remove("d-none");
  box.textContent = "Lettura in corso: fino a 22 richieste a EFFIS…";
  try {
    const sheet = await ask("/api/fire?id=" + encodeURIComponent(id));
    const rows = sheet.days.map((d) => `<tr><th scope="row">${day(d.day)}</th>
      <td>${d.fwi === null ? "non disponibile" : number(d.fwi)}</td><td>${d.fwi === null ? "" : CLASSES[d.class]}</td></tr>`).join("");
    const rank = sheet.rank ? `È il ${sheet.rank.by_area}º per superficie fra i ${sheet.rank.of} che EFFIS elenca nel comune dal ${sheet.rank.from_year}.` : "";
    const none = sheet.days_available === 0 ? `<p class="small">Le mappe del pericolo di EFFIS partono dal 31 maggio 2024: per questo incendio non ci sono.</p>` : "";
    box.innerHTML = `<h3 class="h6">Incendio del ${day(sheet.fire.day)}: ${number(sheet.fire.area_ha)} ettari</h3>
      <p class="small mb-2">Bruciato: ${cover(sheet.fire.land_cover_pct)}. ${rank}</p>${none}
      <table class="context small"><thead><tr><th>Giorno</th><th>FWI</th><th>Classe ufficiale</th></tr></thead><tbody>${rows}</tbody></table>
      <p class="small text-secondary mb-0 mt-2">Letto al centro del perimetro (${number(sheet.point.lat)}° N, ${number(sheet.point.lon)}° E) con ${sheet.requests} richieste, il ${sheet.source.read_at} UTC. Il pericolo del meteo non spiega da solo un incendio.</p>`;
  } catch (error) {
    box.textContent = "Non letto: " + error.message;
  }
}

function showTrust(answer) {
  const t = answer.trust, items = [];
  items.push(`Il layer di EFFIS parte dal ${answer.source.layer_first_year}: prima, nessun incendio vuol dire nessun dato.`);
  if (t.smallest_ha !== null) items.push(`L'incendio più piccolo mappato qui è di ${number(t.smallest_ha)} ettari. Sotto i 30 ettari EFFIS mappa solo una parte degli incendi.`);
  if (t.revision_median_days !== null) items.push(`Una riga viene rivista dopo l'incendio: qui l'ultima revisione arriva dopo ${number(t.revision_median_days)} giorni (mediana), ed entro ${number(t.revision_p90_days)} giorni in 9 casi su 10. Gli ettari possono cambiare.`);
  items.push("Gli ettari sono quelli dichiarati da EFFIS, non ricalcolati.");
  items.push("Per gli incendi piccoli il riferimento è il catasto regionale delle aree percorse dal fuoco, non questa pagina.");
  $("trust").innerHTML = items.map((text) => `<li>${text}</li>`).join("");
  $("read-at").textContent = `Aree bruciate lette il ${answer.source.read_at} (UTC) dal layer ${answer.source.layer}.`;
}

function showMap(collection, place) {
  const map = L.map("map").setView([place.lat, place.lon], 11);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 16, attribution: "© OpenStreetMap" }).addTo(map);
  const layer = L.geoJSON(collection, {
    style: { color: "#b3541e", weight: 1, fillOpacity: 0.45 },
    onEachFeature: (feature, shape) => {
      const p = feature.properties;
      shape.bindPopup(`${day(String(p.FIREDATE).slice(0, 10))}<br>${number(Number(p.AREA_HA))} ettari`);
    },
  }).addTo(map);
  if (collection.features.length) map.fitBounds(layer.getBounds(), { maxZoom: 13 });
}

async function main() {
  const place = await ask("/api/config");
  $("title").textContent = place.title;
  document.title = `${place.title}: aree bruciate e pericolo incendi`;
  $("version").textContent = place.version;
  ask("/api/danger").then(showDanger).catch(fail);
  try {
    const answer = await ask("/api/burnt");
    showYears(answer); showFires(answer); showTrust(answer);
    showMap(await ask("/api/perimeters"), place);
  } catch (error) { fail(error); }
}

main().catch(fail);
