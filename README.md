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

## Check Risk

1. Enter a town name such as Uttarkashi or Dehradun. Choosing a listed town starts loading its readings automatically. You can also select **Fetch Data** to fill in the available rainfall, elevation, slope, vegetation and surface clay readings. The sources and time windows appear under **Environmental readings**.
2. Select **Check Risk**. You can also use it directly without fetching the readings first. The result appears below the button, even if a separate weather or satellite service fails. Clicking a map point checks that point automatically.
3. For a town, read the percentage of **town area** in each class. For a point, read the NASA susceptibility class on a scale from 1 to 5. Neither reports the probability of an event today. Below the map, **Recent rainfall** compares the prior calendar day with a seven-day experimental model. The **Reports** toggle shows historical reports on the map.

## Reading the map

- **Town analysis** looks for the named municipality. It uses one of 94 bundled boundaries if available, otherwise [OpenStreetMap Nominatim](https://nominatim.org/release-docs/latest/api/Search/) and then [Swachh Bharat Mission municipal boundaries via DataMeet](https://github.com/ramSeraph/indian_admin_boundaries/releases/tag/urban). The SBM fallback downloads an archive on first use and caches the regional subset. Ambiguous or missing boundaries return an error. A district, centre point or arbitrary radius cannot substitute for a town.
- **Map point** keeps the clicked latitude and longitude. Each source has its own pixel footprint. The regional class comes from the containing NASA cell. Identical nearby values may belong to the same source pixel.
- **Susceptibility** uses the [NASA Global Landslide Susceptibility ImageServer](https://gis.earthdata.nasa.gov/portal/rest/services/Landslides/Global_Landslide_Susceptibility/ImageServer), a static map at 30 arc seconds (roughly 1 km). Classes 4 and 5 are high, 3 is moderate, and 1 and 2 are low. The app clips cells to the municipal polygon, subtracts holes, and weights by approximate spherical area. Percentages are shares of the town. Water and unknown pixels remain in the denominator as unavailable. These values are not event probabilities. A pixel may include multiple hillsides.
- **Slope** uses the neighbouring surface heights in [Copernicus GLO-30](https://copernicus-dem-30m.s3.amazonaws.com/readme.html). The separate 500 m context ring is measured from the selected terrain cells. It is not a runout model. When GLO-30 is unavailable, [Open-Meteo GLO-90](https://open-meteo.com/en/docs/elevation-api) provides a coarser fallback. It samples the pin or up to 20 locations inside the town and estimates slope from four neighbouring heights per location. The summary identifies these samples separately from the full terrain grid. No default slope or elevation is used.
- **Vegetation** uses the first usable scene among up to three recent [Sentinel-2 L2A scenes](https://github.com/Element84/earth-search/blob/main/docs/collections/sentinel-2-l2a.md) within 40 days. Red and near-IR reflectances use STAC calibration and cloud masking. **Soil** shows [SoilGrids](https://docs.isric.org/globaldata/soilgrids/) modelled clay, sand and silt fractions for the top 5 cm. These are not lab measurements or a verified soil category. Point sampling uses the pin. Town summaries sample both sources on the terrain grid, without creating finer native resolution.
- **Rainfall** distinguishes recent station totals from [Open-Meteo](https://open-meteo.com/en/docs) model output. A town includes only stations inside it. A point can show up to three stations within 50 km with their distances. Only a coincident gauge supplies a point observation in the summary. Model rain plus showers covers the last 24 complete hours in IST. The town range is over distinct available weather cells sampled inside the town, not an area average. The separate seven-day forecast covers rainfall only. Weather does not modify NASA classes.
- **Unavailable** means a layer, record or boundary could not be verified. A reported 0 mm is a valid observation. Missing data stays missing. If Leaflet cannot load, the coordinate grid remains clickable.

## Bundled public data

Town checks and point classes within the map extent can run offline. A street basemap, new environmental readings and further town searches need network access. A local coordinate grid remains usable offline.

- `data/towns.geojson` includes 88 Uttarakhand municipal features from [Swachh Bharat Mission via DataMeet](https://github.com/ramSeraph/indian_admin_boundaries/releases/tag/urban) (SBM_ULBs, state code 5). Identical duplicate shapes were removed. The two conflicting Hardwar shapes were excluded.
- The six other municipal outlines (Uttarkashi, Joshimath, Nandprayag, Gangotri, Haridwar and both parts of Devprayag) are from [BharatViz](https://geo.bharatviz.org/geojsons/admin/villages-nwdp/uttarakhand.geojson). Boundaries by Survey of India via the National Water Data Portal, NWIC, Ministry of Jal Shakti. These simplified boundaries can differ from the current municipal limits. Source codes are stored with each feature.
- `data/nasa-uttarakhand.npz` is a lossless crop of the NASA Global Landslide Susceptibility class layer (Stanley and Kirschbaum, 2017). The [original export](https://gis.earthdata.nasa.gov/portal/rest/services/Landslides/Global_Landslide_Susceptibility/ImageServer/exportImage?bbox=77.4%2C28.60006000333326%2C81.25%2C31.60006000333326&bboxSR=4326&imageSR=4326&size=462%2C360&format=tiff&pixelType=S8&interpolation=RSP_NearestNeighbor&adjustAspectRatio=false&compression=LZ77&f=image) uses WGS84 and nearest-neighbour sampling at native grid alignment. The archive stores raw classes and the west, north, pixel width and pixel height metadata. Missing pixels fall through to the cache and the online service. Rain does not change this static map.

## Optional local sources

Keep the bundled files in the `data` directory alongside app.py. Use verified data only.

| File | Expected data |
| --- | --- |
| towns.geojson | WGS84 FeatureCollection of municipal polygons or multipolygons with name, source and optional aliases. Coordinates are longitude then latitude. |
| rainfall.csv | Headers `station,lat,lon,end_utc,rainfall_24h_mm,source`. The end timestamp must include a UTC offset. Observations older than 24 hours or in the future are discarded. |
| imd_stations.csv | Headers `id,lat,lon` for verified IMD station IDs to join with current observations. |
| Copernicus_DSM_COG_10_N30_00_E078_00_DEM.tif | Example GLO-30 COG filename. Put original tiles here to read them locally. |

With neither station file, the app requests the [IMD city station feed](https://mausam.imd.gov.in/imd_latest/contents/api.pdf) with 24-hour totals ending at 08:30 IST. IMD may require IP approval. Local station files override this feed. Set NOMINATIM_USER_AGENT in .env to identify a deployed installation. Public Nominatim lookups are limited to one request per second per process. Use a suitable provider for higher traffic.

The application caches public NASA cell classes in data/nasa-2017.sqlite and regional SBM boundaries in data/sbm-uttarakhand.json. No modelled rain or satellite data is silently reused as a new observation. Restart after changing a boundary. Point coordinates are sent to relevant providers when requesting layers. The local Flask development server can log request URLs.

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

`/demo` runs the legacy Random Forest separately. The training inputs in landslide_dataset.csv are synthetic. Run `python train_model.py` only to rebuild this demonstration model. Use trusted model files. The map never calls the classifier. Use the **Legacy ML demo** footer link for manual classroom examples. History and CSV export refer to demo submissions. The old fixed values in dataset.json are not used.

## Verification

The offline tests check the bundled boundaries and NASA raster, and use synthetic geometry and mocked provider responses for error cases. For a live smoke check, search for a town and verify its outline and source, compare the class shares with the map, click two points and compare the coordinates with their requests, then check the observation dates and station distances. A live service failure should show missing data rather than a low class or a number invented by the app.

With Node.js 18 or newer, these optional checks exercise the frontend state using a small DOM stand-in and the Flask test client. The dashboard test supplies controlled weather and terrain fixtures. The rain page test replays every held-out case and sends edited input to the scoring endpoint.

```powershell
node tests/dashboard.js .\venv\Scripts\python.exe
node tests/rain_page.js .\venv\Scripts\python.exe
```
