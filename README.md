<p align="center">
  <img src="static/ridgeline.svg" width="560" alt="Layered green Himalayan ridges at sunrise">
</p>

<h1 align="center">Landslide Guard</h1>

<p align="center">
  Explore landslide susceptibility across Uttarakhand, from a whole town to a single map pin.
</p>

<p align="center">
  <strong>94 municipal boundaries</strong> &nbsp;·&nbsp;
  <strong>114 historical reports</strong> &nbsp;·&nbsp;
  <strong>12 soil textures</strong>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#read-the-gauge">Read the gauge</a> ·
  <a href="#data-sources">Data sources</a> ·
  <a href="#rainfall-experiment">Rainfall experiment</a> ·
  <a href="#development">Development</a>
</p>

Search for **Uttarkashi** to see how susceptibility varies across the municipality. Drop a pin to inspect one map cell, then open **Readings** to compare rainfall, soil, slope and vegetation at that location. A separate experiment lets you replay the week before a reported landslide.

> [!IMPORTANT]
> The map shows where terrain may be susceptible to landslides. It cannot predict when one will occur, how far debris will travel or whether a plot is safe. For warnings, check [GSI Bhusanket](https://bhusanket.gsi.gov.in/) and local authorities.

## Quick start

Use **Python 3.13** and Git. The dashboard runs without a trained `model.pkl`. New map and weather requests need an internet connection.

```sh
git clone https://github.com/ashutosh-raturi12/landslide-prediction-ml.git
cd landslide-prediction-ml
```

**Windows · PowerShell**

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe app.py --open
```

On later visits, double-click [Start-Dashboard.cmd](Start-Dashboard.cmd) to launch the app again. Keep the console open while browsing.

<details>
<summary><strong>macOS and Linux</strong></summary>

```sh
python3.13 -m venv venv
./venv/bin/python -m pip install -r requirements.txt
./venv/bin/python app.py --open
```

</details>

The browser opens at [127.0.0.1:5000](http://127.0.0.1:5000/) by default. If that port is busy, `--open` picks a free port and prints the address. Press `Ctrl+C` to stop the server.

## Read the gauge

1. Choose **Town analysis** and enter a name, or choose **Map point** and click the map.
2. Select **Check Risk** to open the circular gauge. You can do this while other readings load.
3. Open **View soil & readings** to inspect the same selection. Use the sun or moon button to switch themes.

### One town, two different questions

These two examples use the **saved NASA map**. With the app running on port 5000, open either link to reproduce the result.

| Selection | Gauge | What it measures |
| --- | ---: | --- |
| [Dehradun municipality](http://127.0.0.1:5000/risk?town=Dehradun&source=archive) | **9.76%** | Share of the municipal area in the high and very high classes. |
| [Pin inside Dehradun](http://127.0.0.1:5000/risk?lat=30.32&lon=78.04&source=archive) | **1 / 5** | Susceptibility class of the cell containing 30.32° N, 78.04° E. |

The pin falls in a very low susceptibility cell. Other parts of the same town fall in higher classes. **Neither value gives the chance of a landslide today.**

<details>
<summary><strong>How the map handles boundaries, resolution and missing data</strong></summary>

- **Town.** The app verifies the checksum of the [published municipal boundaries][release]. If a town is missing or the release is unavailable, it tries [OpenStreetMap Nominatim][osm] and then [Swachh Bharat Mission via DataMeet][sbm]. The latter downloads an archive on first use and keeps the regional subset in memory. An ambiguous or missing boundary produces an error. The app never substitutes a district, centre point or fixed radius.
- **Area.** The app clips NASA cells to the boundary, subtracts holes and weights each overlap by its approximate spherical area. Classes 1–2 are low or very low, 3 is moderate and 4–5 are high or very high. Water and unknown cells stay in the denominator as unclassified area.
- **Pin.** The app keeps your coordinates. The NASA layer has 30 arc-second cells, roughly 1 km across. Two nearby pins can share the same value. If Leaflet fails to load, the coordinate grid remains clickable.
- **Saved map.** Online lookup is the default. If a request fails, **View saved map data** explicitly loads the archived boundary and susceptibility grid. Environmental readings still need online sources. A missing value stays unavailable, while a measured `0 mm` remains valid.

</details>

## Data sources

The gauge uses the static [NASA Global Landslide Susceptibility map][nasa]. The readings below provide context and leave the gauge unchanged.

| Reading | Source | What the dashboard shows |
| --- | --- | --- |
| Elevation and slope | [Copernicus GLO-30][dem] · [Open-Meteo GLO-90][elevation] | Heights and slopes derived from nearby elevations, with a separate 500 m band around the selection. |
| Soil texture | [SoilGrids][soil] · [USDA texture triangle][usda] | Sand, silt and clay in the top 5 cm, classified into 12 possible textures. |
| Vegetation | [Sentinel-2 L2A][sentinel] | A vegetation index (NDVI) from red and near-infrared reflectance after cloud masking. |
| Observed rain | [IMD stations][imd] | Station totals for the 24 hours ending at 08:30 IST, with distance shown for nearby gauges. |
| Modelled rain | [Open-Meteo][weather] | The last 24 complete hours of rain and showers, plus a seven-day rainfall outlook. |
| Historical events | [NASA COOLR][coolr] | Rain-related reports from 2008–2018. Toggle **Reports** on the map to inspect them. |

<details>
<summary><strong>Sampling rules and online service limits</strong></summary>

- **Terrain.** When GLO-30 is unavailable, the coarser fallback samples the pin or up to 20 points inside the town. It uses four neighbouring elevations for each slope estimate. The surrounding band provides terrain context only.
- **Soil and vegetation.** Town summaries sample both layers on the terrain grid. Several samples may share a source pixel. The app requests [soil fractions][wcs] independently and assigns a texture only when all three total 1,000 ± 1 g/kg. Texture percentages count classified samples. For NDVI, it checks up to three recent scenes within 40 days and uses the first usable scene with STAC calibration.
- **Rain.** A town includes stations inside its boundary. A pin can show up to three stations within 50 km. Only a gauge at the pin supplies a direct observation there. The town weather range covers distinct available model cells sampled inside the boundary. IMD access can be restricted.
- **Updates and privacy.** Station data refreshes every 15 minutes and the reports overlay refreshes hourly, so the count may differ from the training snapshot. External services receive the coordinates needed for lookups. The server can log request URLs. For deployment, set `NOMINATIM_USER_AGENT` in `.env` using [.env.example](.env.example). Nominatim requests are limited to one per second per process.

</details>

<details>
<summary><strong>Map files and attribution</strong></summary>

- [towns.geojson](data/towns.geojson) contains 88 Uttarakhand municipal outlines from [SBM via DataMeet][sbm] (state code 5). Identical shapes were deduplicated and two conflicting Hardwar shapes were excluded. The remaining six municipal features cover Uttarkashi, Joshimath, Nandprayag, Gangotri, Haridwar and both parts of Devprayag. These come from the Survey of India via the National Water Data Portal, NWIC, Ministry of Jal Shakti, distributed by [BharatViz][bharatviz]. Simplified boundaries can differ from current municipal limits.
- [nasa-uttarakhand.npz](data/nasa-uttarakhand.npz) stores a lossless crop of the NASA class layer (Stanley and Kirschbaum, 2017). The [WGS84 export][export] uses nearest-neighbour sampling at native grid alignment. The archive preserves raw classes, the western and northern edges, and pixel dimensions.

</details>

## Rainfall experiment

Open **Rain model** at `/model`. Pick one of 45 historical test cases, edit the seven daily totals and select **Test rain pattern**. The event day is excluded. A higher rank indicates a wetter pattern relative to 2008–2014.

### How often did a reported day rank higher?

| Rainfall input | Ranking score on 2015–2018 reports |
| --- | ---: |
| Previous day alone | **64.7%** |
| Trained model using the previous week | 62.3% |
| Three-day total | 61.9% |
| Seven-day total | 48.5% |

**Yesterday’s rainfall alone outperformed the trained model on these cases.** Each percentage measures how often a reported day outranked a comparison day in the same grid cell, month and year. Ties earn half credit. The experiment measures neither classification accuracy nor the probability of a future landslide.

<details>
<summary><strong>Training method, evaluation and limitations</strong></summary>

1. Group the 114 reports by ERA5 cell and date. This gives 109 distinct reported cell-days. Match each one with days without a qualifying report in the same cell, month and year. Some landslides may have gone unreported.
2. For each day, use three preceding rainfall windows in millimetres — yesterday, days 2–3 and days 4–7. Apply `log(1 + total)` to each. Fit nonnegative pairwise logistic regression weights on 64 reported cell-days from 2008–2014. Select L2 regularization by holding out one year at a time from 2010 through 2014.
3. Evaluate on the remaining 45 reported cell-days across 37 dates in 2015–2018. Average first within each report date, then across dates so a single storm carries less weight. At the training 90th percentile, the model flagged 20 of 45 reported cell-days and 347 of 1,246 distinct comparison cell-days.

The displayed rank counts how many of 99 training cutoffs the score strictly exceeds. The reference pools all seasons and 37 cells selected using the full inventory. The test measures performance on later dates. It cannot establish performance across all of Uttarakhand.

The dashboard computes ranks only for complete weeks. Live weather uses Open-Meteo rain and showers, while training used ERA5. Live performance remains unverified. The rainfall model uses no information from the susceptibility map, slope, vegetation or soil layers.

</details>

<details>
<summary><strong>Training data and reproducibility</strong></summary>

- [uttarakhand_glc.csv](data/uttarakhand_glc.csv) contains 114 Global Landslide Catalog reports retained from 221 [regional NASA COOLR results][query]. The filters cover 2008–2018, rain-related triggers (rain, continuous rain, downpour or monsoon), and location accuracy recorded as exact, 1, 5 or 10 km. Zero represents the catalogue's exact category. The catalogue date is retained and coordinates are rounded to the nearest quarter degree. See [Kirschbaum et al. (2015)][kirschbaum] and [Juang et al. (2019)][juang].
- [era5_rain.csv.gz](data/era5_rain.csv.gz) contains 149,110 daily totals for 37 ERA5 grid cells from [Open-Meteo historical weather][history]. Grid centres appear first in `location_id` order. The request covers 2007-12-20 through 2018-12-31, using `models=era5`, `daily=rain_sum`, `timezone=Asia/Kolkata`, `cell_selection=nearest` and `format=csv`. The 0.25° grid is much coarser than a hillslope. Contains modified Copernicus Climate Change Service information via Open-Meteo, [CC BY 4.0][cc].
- Uncompressed weather CSV SHA-256 is `e932766f3c7cacb8c5755c00a214eaa473a35d80fc4bd1ce74db0d3bbf726e8a`.

Run `python train_rain.py` in the activated environment to rebuild [rain_model.json](data/rain_model.json) and [rain_examples.json](data/rain_examples.json) from these snapshots. Restart Flask to load them.

</details>

## Development

| Where to start | What it does |
| --- | --- |
| [app.py](app.py) · [town_map.py](town_map.py) | Flask routes, location selection and gauge calculations |
| [boundaries.py](boundaries.py) · [zones.py](zones.py) | Municipal boundaries and NASA cell coverage |
| [layers.py](layers.py) · [soil_texture.py](soil_texture.py) · [rain.py](rain.py) | Terrain, vegetation, soil and weather lookups |
| [train_rain.py](train_rain.py) · [rain_model.py](rain_model.py) | NumPy training, evaluation and rainfall ranks |
| [templates](templates/) · [static](static/) | Jinja pages, Leaflet map, JavaScript and light/dark themes |

### Run the tests

From the repository root in PowerShell, run the Python suite first. The three optional frontend checks require Node.js 18 or newer.

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests
node tests/dashboard.js .\venv\Scripts\python.exe
node tests/rain_page.js .\venv\Scripts\python.exe
node tests/web_reports.js
```

The tests use bundled snapshots and controlled service responses. To check live data, verify a town outline, compare two pins, and inspect station distances and observation times on **Readings**.

<details>
<summary><strong>Legacy classroom demo</strong></summary>

The Random Forest at `/demo` uses [synthetic training data](landslide_dataset.csv). Run `python train_model.py` in the activated environment to rebuild its local `model.pkl`. Only load trusted model files. The map never calls this classifier. History and CSV export cover demo submissions.

</details>

[release]: https://raw.githubusercontent.com/ashutosh-raturi12/landslide-prediction-ml/1a07fb56ca1c349edbebf79dc55cff6841a5df06/data/towns.geojson
[osm]: https://nominatim.org/release-docs/latest/api/Search/
[sbm]: https://github.com/ramSeraph/indian_admin_boundaries/releases/tag/urban
[nasa]: https://gis.earthdata.nasa.gov/portal/rest/services/Landslides/Global_Landslide_Susceptibility/ImageServer
[dem]: https://copernicus-dem-30m.s3.amazonaws.com/readme.html
[elevation]: https://open-meteo.com/en/docs/elevation-api
[sentinel]: https://github.com/Element84/earth-search/blob/main/docs/collections/sentinel-2-l2a.md
[soil]: https://docs.isric.org/globaldata/soilgrids/
[usda]: https://www.nrcs.usda.gov/resources/education-and-teaching-materials/soil-texture-calculator
[weather]: https://open-meteo.com/en/docs
[bharatviz]: https://geo.bharatviz.org/geojsons/admin/villages-nwdp/uttarakhand.geojson
[export]: https://gis.earthdata.nasa.gov/portal/rest/services/Landslides/Global_Landslide_Susceptibility/ImageServer/exportImage?bbox=77.4%2C28.60006000333326%2C81.25%2C31.60006000333326&bboxSR=4326&imageSR=4326&size=462%2C360&format=tiff&pixelType=S8&interpolation=RSP_NearestNeighbor&adjustAspectRatio=false&compression=LZ77&f=image
[imd]: https://mausam.imd.gov.in/imd_latest/contents/api.pdf
[wcs]: https://docs.isric.org/globaldata/soilgrids/wcs.html
[coolr]: https://gis.earthdata.nasa.gov/portal/rest/services/Landslides/COOLR_Reports_Points/FeatureServer/0
[query]: https://gis.earthdata.nasa.gov/portal/rest/services/Landslides/COOLR_Reports_Points/FeatureServer/0/query?where=admin_division_name+IN+%28%27Uttarakhand%27%2C%27Uttaranchal%27%29&outFields=event_id%2Cevent_date%2Clatitude%2Clongitude%2Clocation_accuracy%2Clandslide_trigger%2Cevent_import_source&returnGeometry=false&f=geojson
[kirschbaum]: https://doi.org/10.1016/j.geomorph.2015.03.016
[juang]: https://doi.org/10.1371/journal.pone.0218657
[history]: https://open-meteo.com/en/docs/historical-weather-api
[cc]: https://creativecommons.org/licenses/by/4.0/
