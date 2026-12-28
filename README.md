# Landslide Guard for Uttarakhand

Enter a town name on the dashboard or click a map point. The map answers where landslides may start. It cannot tell you whether a landslide will occur today or how far debris will travel. Check the [Geological Survey of India](https://bhusanket.gsi.gov.in/) and local authorities for advisories.

## Run on Windows

Double-click **Start-Dashboard.cmd** in the project directory to start Flask and open the dashboard. Keep the console open. When another server is using port 5000, the launcher opens a new local port and prints its address. Use that tab. If you already have the project environment, you can also use these PowerShell commands in the project folder.

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m unittest discover -s tests
.\venv\Scripts\python.exe app.py
```

For a fresh checkout use Python 3.13 and create a virtual environment with `python -m venv venv` first. [Open the dashboard](http://127.0.0.1:5000/). A working internet connection is needed to retrieve new external layers. The app can start without model.pkl.

## Location pages

1. **Risk map** at `/` lets you enter a town name or click a map point. Selecting a listed town or placing a pin loads the available online readings. **Fetch Data** also starts a lookup.
2. **Check Risk** opens `/risk` using the town or the selected latitude and longitude. The server recomputes the result and ignores any score in the URL. It works before other readings finish loading. The town gauge shows the high and very high **area share**. The pin gauge shows the regional NASA class from 1 to 5. Neither number is the probability of a landslide today.
3. **Readings** at `/readings` shows soil texture, elevation, slope, vegetation, rainfall and the weather outlook. Links between pages retain the selection. The **Rain model** page is for evaluating historical cases.
4. The sun/moon control changes the theme for every page. It follows the device by default and stores the selected theme locally when storage is available.

## Reading the map

- **Town analysis** looks for the named municipality. It requests the [published boundary release](https://raw.githubusercontent.com/ashutosh-raturi12/landslide-prediction-ml/1a07fb56ca1c349edbebf79dc55cff6841a5df06/data/towns.geojson) containing 94 polygons and verifies the file checksum. For missing towns or an inaccessible release it tries [OpenStreetMap Nominatim](https://nominatim.org/release-docs/latest/api/Search/) and then [Swachh Bharat Mission municipal boundaries via DataMeet](https://github.com/ramSeraph/indian_admin_boundaries/releases/tag/urban). The SBM fallback downloads an archive on first use and retains the regional subset in memory. Ambiguous or missing boundaries return an error. A district, centre point or arbitrary radius cannot substitute for a town.
- **Map point** keeps the clicked latitude and longitude. Each source has its own pixel footprint. The regional class comes from the containing NASA cell. Identical nearby values may belong to the same source pixel.
- **Susceptibility** uses the [NASA Global Landslide Susceptibility ImageServer](https://gis.earthdata.nasa.gov/portal/rest/services/Landslides/Global_Landslide_Susceptibility/ImageServer), a static map at 30 arc seconds (roughly 1 km). Classes 4 and 5 are high, 3 is moderate, and 1 and 2 are low. The app clips cells to the municipal polygon, subtracts holes, and weights by approximate spherical area. Percentages are shares of the town. Water and unknown pixels remain in the denominator as unavailable. These values are not event probabilities. A pixel may include multiple hillsides.
- **Slope** uses the neighbouring surface heights in [Copernicus GLO-30](https://copernicus-dem-30m.s3.amazonaws.com/readme.html). The separate 500 m context ring is measured from the selected terrain cells. It is not a runout model. When GLO-30 is unavailable, [Open-Meteo GLO-90](https://open-meteo.com/en/docs/elevation-api) provides a coarser fallback. It samples the pin or up to 20 locations inside the town and estimates slope from four neighbouring heights per location. The summary identifies these samples separately from the full terrain grid. No default slope or elevation is used.
- **Vegetation** uses the first usable scene among up to three recent [Sentinel-2 L2A scenes](https://github.com/Element84/earth-search/blob/main/docs/collections/sentinel-2-l2a.md) within 40 days. Red and near-IR reflectances use STAC calibration and cloud masking. **Soil** shows [SoilGrids](https://docs.isric.org/globaldata/soilgrids/) modelled clay, sand and silt fractions for the top 5 cm. The app applies the [USDA texture triangle](https://www.nrcs.usda.gov/resources/education-and-teaching-materials/soil-texture-calculator) to each location with all three fractions summing to 1,000 ± 1 g/kg, allowing for rounding. Incomplete samples remain unclassified. Town texture percentages count classified sample locations. Multiple samples may share one source cell. These modelled textures are separate from the risk calculation. Point sampling uses the pin. Town summaries sample both sources on the terrain grid, without creating finer native resolution.
- **Rainfall** distinguishes recent station totals from [Open-Meteo](https://open-meteo.com/en/docs) model output. A town includes only stations inside it. A point can show up to three stations within 50 km with their distances. Only a coincident gauge supplies a point observation in the summary. Model rain plus showers covers the last 24 complete hours in IST. The town range is over distinct available weather cells sampled inside the town, not an area average. The separate seven-day forecast covers rainfall only. Weather does not modify NASA classes.
- **Unavailable** means a layer, record or boundary could not be verified. A reported 0 mm is a valid observation. Missing data stays missing. If Leaflet cannot load, the coordinate grid remains clickable.

## Bundled public data

Online lookups are the default. If the map service fails, **View saved map data** explicitly selects the reference geography and NASA grid with `source=archive`. The page is labelled **Saved map**. Weather, vegetation, soil and terrain readings always require an online source. No missing reading becomes a default value.

- `data/towns.geojson` includes 88 Uttarakhand municipal features from [Swachh Bharat Mission via DataMeet](https://github.com/ramSeraph/indian_admin_boundaries/releases/tag/urban) (SBM_ULBs, state code 5). Identical duplicate shapes were removed. The two conflicting Hardwar shapes were excluded.
- The six other municipal outlines (Uttarkashi, Joshimath, Nandprayag, Gangotri, Haridwar and both parts of Devprayag) are from [BharatViz](https://geo.bharatviz.org/geojsons/admin/villages-nwdp/uttarakhand.geojson). Boundaries by Survey of India via the National Water Data Portal, NWIC, Ministry of Jal Shakti. These simplified boundaries can differ from the current municipal limits. Source codes are stored with each feature.
- `data/nasa-uttarakhand.npz` is a lossless crop of the NASA Global Landslide Susceptibility class layer (Stanley and Kirschbaum, 2017). The [original export](https://gis.earthdata.nasa.gov/portal/rest/services/Landslides/Global_Landslide_Susceptibility/ImageServer/exportImage?bbox=77.4%2C28.60006000333326%2C81.25%2C31.60006000333326&bboxSR=4326&imageSR=4326&size=462%2C360&format=tiff&pixelType=S8&interpolation=RSP_NearestNeighbor&adjustAspectRatio=false&compression=LZ77&f=image) uses WGS84 and nearest-neighbour sampling at native grid alignment. The archive stores raw classes and the west, north, pixel width and pixel height metadata. The saved map keeps missing pixels unclassified. Rain does not change this static map.

## Online layers

The app requests the [IMD city station feed](https://mausam.imd.gov.in/imd_latest/contents/api.pdf) with 24-hour totals ending at 08:30 IST. The provider may restrict access. Station metadata is refreshed every 15 minutes. The map overlay requests historical rain-related events from NASA COOLR once per hour. Its count can differ from the training snapshot. The app reads SoilGrids fractions independently using the [ISRIC coverage service](https://docs.isric.org/globaldata/soilgrids/wcs.html). A missing fraction leaves the remaining measurements visible.

The bundled reference files support the town suggestion list, explicitly selected saved maps and reproducible model evaluation. The live layers do not read local station CSV or DEM overrides. Set NOMINATIM_USER_AGENT in .env to identify a deployed installation. Public Nominatim lookups are limited to one request per second per process. Station and remote sensing services receive the relevant coordinates. The local development server can log request URLs.

## Rain model and real landslide data

The **Rain model** page at `/model` lets you replay 45 historical cases, change the seven daily rain totals and test a custom scenario. It also links to the report CSV, compressed weather CSV and model parameters. The dashboard only shows ranks when the weather service supplies complete previous weeks. Scores describe rainfall patterns and do not estimate an event probability.

### Source snapshots

- [NASA COOLR Reports Points](https://gis.earthdata.nasa.gov/portal/rest/services/Landslides/COOLR_Reports_Points/FeatureServer/0) supplied the Global Landslide Catalog (GLC) records. [Regional query](https://gis.earthdata.nasa.gov/portal/rest/services/Landslides/COOLR_Reports_Points/FeatureServer/0/query?where=admin_division_name+IN+%28%27Uttarakhand%27%2C%27Uttaranchal%27%29&outFields=event_id%2Cevent_date%2Clatitude%2Clongitude%2Clocation_accuracy%2Clandslide_trigger%2Cevent_import_source&returnGeometry=false&f=geojson) returned 221 reports. The snapshot `data/uttarakhand_glc.csv` retains 114 GLC records dated 2008–2018 with a reported trigger of rain, continuous rain, downpour or monsoon, and location precision marked exact, 1, 5 or 10 km. Zero represents the catalogue's exact category. The date is the catalogue date. Each location_id links to the closest quarter-degree grid coordinate by rounding latitude and longitude. See [Kirschbaum et al., 2015](https://doi.org/10.1016/j.geomorph.2015.03.016) and [Juang et al., 2019](https://doi.org/10.1371/journal.pone.0218657).
- `data/era5_rain.csv.gz` contains [Open-Meteo historical weather](https://open-meteo.com/en/docs/historical-weather-api) for 37 ERA5 cells. The first CSV block lists grid centres in location_id order. The second holds 149,110 daily rain totals in mm. The archive request used these coordinates, `models=era5`, `daily=rain_sum`, `timezone=Asia/Kolkata`, `cell_selection=nearest`, `format=csv`, from 2007-12-20 through 2018-12-31. Uncompressed SHA-256 is `e932766f3c7cacb8c5755c00a214eaa473a35d80fc4bd1ce74db0d3bbf726e8a`. Contains modified Copernicus Climate Change Service information via Open-Meteo, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). ERA5 is a weather reanalysis with a 0.25° grid, much coarser than a hillslope or rain gauge.

### Training and validation

Run `python train_rain.py` to rebuild `data/rain_model.json` and `data/rain_examples.json` from the two local snapshots. Restart Flask to load the new parameters. NumPy is sufficient for this training step.

1. Merge reports sharing a date and cell into 109 distinct reported cell-days. Pair each with days that have no qualifying report in the same cell, month and year. An unreported day might still contain a landslide.
2. Compute log(1 + rain in mm) on three disjoint periods strictly before each day, using yesterday, days 2–3 and days 4–7. Fit nonnegative pairwise logistic weights with L2 regularization. Choose its strength by holding out one year at a time from 2010 to 2014 within the 2008–2014 training set of 64 reported cell-days.
3. Evaluate once on the later 45 reported cell-days covering 37 distinct dates in 2015–2018. The score is the mean fraction of matched days ranked lower, giving ties half credit, averaging within dates and then across dates. The model scored 62.3%. Using prior rain totals alone scored 64.7% for one day, 61.9% for three days and 48.5% for seven days. These rates measure ordering, not classification accuracy. The previous-day baseline is shown first. A threshold at the training 90th percentile caught only 20 of the 45 reported cell-days, also exceeding the threshold on 347 of 1,246 distinct comparison cell-days.
4. A displayed rain rank counts how many of the 99 training percentile cutoffs the score strictly exceeds. Ties stay at the lower rank. Ranks are pooled across all seasons and the 37 sampled cells, which were selected using the full report inventory. These cells do not represent every town. The comparison is temporal and cannot establish statewide generalization. The live feed uses Open-Meteo weather models, including rain and showers, while training used ERA5. Live performance has not been established.

The test set is small, reports are incomplete and several locations can be affected by the same storm. A lack of reports or low rainfall cannot establish safety. Slope, vegetation, soil and the separate NASA susceptibility class do not enter this rainfall-only model. A local forecast would need a more complete dated inventory, consistently measured predictors, independent geographic and prospective validation and calibrated event rates.

## Classroom model

`/demo` runs the legacy Random Forest separately. The training inputs in landslide_dataset.csv are synthetic. Run `python train_model.py` only to rebuild this demonstration model. Use trusted model files. The map never calls the classifier. Use the **Legacy ML demo** footer link for manual classroom examples. History and CSV export refer to demo submissions.

## Verification

The offline tests check the bundled boundaries and NASA raster, and use synthetic geometry and mocked provider responses for error cases. For a live smoke check, search for a town and verify its outline and source, compare the class shares with the map, click two points and compare the coordinates with their requests, then check the observation dates and station distances. A live service failure should show missing data rather than a low class or a number invented by the app.

With Node.js 18 or newer, these optional checks exercise the frontend state using a small DOM stand-in and the Flask test client. The dashboard test supplies controlled weather and terrain fixtures. The rain page test replays every held-out case and sends edited input to the scoring endpoint.

```powershell
node tests/dashboard.js .\venv\Scripts\python.exe
node tests/rain_page.js .\venv\Scripts\python.exe
node tests/web_reports.js
```
