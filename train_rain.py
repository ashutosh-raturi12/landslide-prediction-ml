"""Train and evaluate a time-matched rain ranking on Uttarakhand GLC reports."""
from collections import Counter, defaultdict
import csv
from datetime import date, timedelta
import gzip
import json
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parent / "data"
START = date(2008, 1, 1)
SPLIT = date(2015, 1, 1)


def load_archive(folder=DATA):
    with gzip.open(folder / "era5_rain.csv.gz", "rt", encoding="utf-8-sig") as f:
        meta, values = f.read().strip().split("\n\n")
    sites = {}
    for row in csv.DictReader(meta.splitlines()):
        if row["timezone"] != "Asia/Kolkata":
            raise ValueError("Rain data must use Indian calendar days")
        sites[int(row["location_id"])] = (float(row["latitude"]), float(row["longitude"]))
    by_day = defaultdict(dict)
    for i, day, mm in csv.reader(values.splitlines()[1:]):
        i, day, mm = int(i), date.fromisoformat(day), float(mm)
        if i not in sites or day in by_day[i] or not np.isfinite(mm) or mm < 0:
            raise ValueError("Invalid or duplicate daily rainfall")
        by_day[i][day] = mm
    with (folder / "uttarakhand_glc.csv").open(encoding="utf-8") as f:
        reports = list(csv.DictReader(f))
    keys = set()
    for r in reports:
        i, day = int(r["location_id"]), date.fromisoformat(r["event_date"])
        if tuple(round(float(r[k])*4)/4 for k in ("latitude","longitude")) != sites[i]:
            raise ValueError("Location mismatch")
        if r["landslide_trigger"] not in ("rain","continuous_rain","monsoon","downpour") or not 0 <= int(r["location_accuracy_km"]) <= 10:
            raise ValueError("Unexpected report")
        keys.add((i,day))
    return sites, by_day, reports, keys


def prior_week(series, day):
    # No observation on the target day can enter its predictors.
    return [series[day-timedelta(days=d)] for d in range(7,0,-1)]


def predictors(weeks):
    x = np.asarray(weeks, dtype=float)
    return np.log1p(np.stack([x[..., -1], x[..., -3:-1].sum(-1), x[..., :-3].sum(-1)], axis=-1))


def design(sites, by_day, keys):
    weeks, cells, dates = [], [], []
    for i in sorted(sites):
        for day in sorted(by_day[i]):
            if day >= START:
                weeks.append(prior_week(by_day[i], day))
                cells.append(i)
                dates.append(day)
    matched = defaultdict(list)
    positives = []
    for idx, (i, day) in enumerate(zip(cells, dates)):
        if (i,day) in keys:
            positives.append(idx)
        else:
            matched[i,day.year,day.month].append(idx)
    groups = {}
    for k in positives:
        d = dates[k]
        controls = matched[cells[k],d.year,d.month]
        if not controls:
            raise ValueError("No matched comparison days")
        groups[k] = np.asarray(controls)
    if len(groups) != len(keys):
        raise ValueError("Reports outside the rainfall archive")
    return np.asarray(weeks), np.asarray(cells), np.asarray(dates), groups


def train(features, dates, groups, cases, ridge):
    # Pairwise logistic regression, constrained to nonnegative rain effects.
    # Each report date has equal weight, including multi-location storms.
    counts = Counter(dates[i] for i in cases)
    x = np.vstack([features[i] - features[groups[i]] for i in cases])
    w = np.concatenate([np.full(len(groups[i]),1/(len(groups[i])*counts[dates[i]])) for i in cases])
    w /= w.sum()
    step = 1 / (0.25*np.linalg.norm(x.T @ (w[:,None]*x),2) + ridge)
    beta = np.zeros(x.shape[1])
    for _ in range(2000):
        grad = ridge*beta - x.T @ (w / (1+np.exp(np.clip(x@beta,-50,50))))
        update = np.maximum(0, beta-step*grad)
        if np.linalg.norm(update-beta) < 1e-10:
            break
        beta = update
    return beta


def by_date(scores, dates, groups, cases):
    compared = defaultdict(list)
    for i in cases:
        margin = scores[i]-scores[groups[i]]
        compared[dates[i]].append(float(np.mean((margin>0) + .5*(margin==0))))
    return np.asarray([np.mean(v) for v in compared.values()])


def build():
    sites, by_day, reports, keys = load_archive()
    weeks, cells, dates, groups = design(sites, by_day, keys)
    train_cases = [i for i in groups if dates[i] < SPLIT]
    test_cases = [i for i in groups if dates[i] >= SPLIT]
    train_mask = dates < SPLIT
    # Fix the candidate family and select shrinkage using pre-2015 years only.
    x = predictors(weeks)
    folds = {}
    for ridge in (0.01, 0.1, 1.0):
        out = []
        for year in range(2010,2015):
            fit = [i for i in train_cases if dates[i].year != year]
            valid = [i for i in train_cases if dates[i].year == year]
            beta = train(x, dates, groups, fit, ridge)
            out.extend(by_date(x@beta, dates, groups, valid))
        folds[ridge] = float(np.mean(out))
    best = max(folds,key=folds.get)
    coef = train(x, dates, groups, train_cases, best)
    score = x@coef
    reference = np.quantile(score[train_mask],np.arange(1,100)/100)
    held = by_date(score,dates,groups,test_cases)
    sites_seen = set(cells[train_cases])
    unseen = [i for i in test_cases if cells[i] not in sites_seen]
    controls = set(int(c) for i in test_cases for c in groups[i])
    # Performance at one pre-set reference threshold for context about missed cases.
    threshold = reference[89]
    metrics = dict(reports=len(reports), locations=len(sites), days=len(weeks),
                   train_cases=len(train_cases), test_cases=len(test_cases), test_dates=len(held),
                   test_start=SPLIT.isoformat(), test_end=max(dates).isoformat(),
                   test_concordance=round(float(held.mean()),4),
                   comparison_days=len(controls),
                   cases_above_p90=int(np.sum(score[test_cases]>threshold)),
                   comparisons_above_p90=int(np.sum(score[list(controls)]>threshold)),
                   new_cell_cases=len(unseen),
                   new_cell_concordance=round(float(by_date(score,dates,groups,unseen).mean()),4) if unseen else None,
                   rain_only_baselines={str(n):round(float(by_date(weeks[:,-n:].sum(1),dates,groups,test_cases).mean()),4)
                                        for n in (1,3,7)})
    model = {"version":"glc-uk-1","train_end":"2014-12-31","ridge":best,
             "coefficients":coef.tolist(), "quantiles":reference.tolist(),
             "one_day_quantiles":np.quantile(weeks[train_mask,-1],np.arange(1,100)/100).tolist(),
             "evaluation":metrics}
    # Keep real held-out cases for the interactive, offline model walkthrough.
    cases = []
    for i in test_cases:
        d, site = dates[i], int(cells[i])
        rows = [r for r in reports if int(r["location_id"])==site and r["event_date"]==d.isoformat()]
        cases.append(dict(day=d.isoformat(), lat=sites[site][0],lon=sites[site][1],
                          ids=[r["event_id"] for r in rows],rain=weeks[i].tolist(),
                          trigger=rows[0]["landslide_trigger"]))
    return model, sorted(cases,key=lambda case:case["day"],reverse=True)


if __name__ == "__main__":
    model, cases = build()
    (DATA/"rain_model.json").write_text(json.dumps(model,indent=2)+"\n",encoding="utf8")
    (DATA/"rain_examples.json").write_text(json.dumps(cases,indent=2)+"\n",encoding="utf8")
    print(model["coefficients"], model["ridge"])
    print(json.dumps(model["evaluation"],indent=2))
