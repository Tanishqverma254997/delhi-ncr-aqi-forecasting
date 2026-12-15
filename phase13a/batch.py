"""Offline audit by default. Only --batch may issue a private point forecast."""

import argparse
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime

import pandas as pd

from phase2.common import ROOT
from phase3a.features import MIN_CITY_STATIONS
from phase3b.features import columns
from phase4.design import DAILY, HOURLY
from phase6a.contracts import schedule_for
from phase10.operations import run_issue

from .collect import BASE, HOUR, LEADS
from .cpcb import UNITS, bulletins, observations
from .features import frames, schemas
from .weather import weather

LAGS = ["pm25_at_cutoff", "pm25_lag_24h", "pm25_lag_168h", "pm25_mean_24h", "pm25_mean_168h"]


@dataclass
class Inputs:
    target: date
    histories: dict
    receipts: dict
    inventory: int | None
    matched: set
    aqi: pd.Series
    daily: dict
    hourly: pd.DataFrame

    @property
    def issue(self):
        return schedule_for(DAILY, self.target).issue

    @classmethod
    def load(cls, folder, target):
        issue = schedule_for(DAILY, target).issue
        h, t, n, m = observations(folder, issue)
        aqi, bt = bulletins(folder, issue)
        daily, hourly, last = weather(folder, issue)
        return cls(target, h, {**t, **bt, "weather": last}, n, m, aqi, daily, hourly)

    def project(self, delay, models):
        # Without OGD, allow a directory-only diagnostic but never issue a forecast.
        network = set(self.histories) if self.inventory is None else self.matched
        joined, stats = frames(
            self.target, delay, self.histories, network, self.aqi, self.daily, self.hourly, models
        )
        daily = joined[DAILY][models[f"daily_point_{delay}h"]["features"]]
        x = joined[HOURLY][models[f"hourly_point_{delay}h"]["features"]]
        complete = set(x.station_id) - set(x.loc[x.isna().any(axis=1), "station_id"])
        selected = sorted(complete & self.matched)
        coverage = {
            "non_null": stats[LAGS].count().to_dict(),
            "missing": {k: sorted(stats.index[stats[k].isna()]) for k in LAGS},
            "all_point_inputs": len(complete),
            "matched_and_complete": selected,
            "city_pm25_count": int(daily.network_pm25_station_count_at_cutoff.iloc[0]),
            "daily_missing": daily.columns[daily.isna().any()].tolist(),
        }
        return joined, coverage

    def audit(self, models):
        return {
            "status": "feasibility_only",
            "issue": self.issue.isoformat(),
            "target": str(self.target),
            "latest_receipt": max(self.receipts.values()).isoformat(),
            "late": sorted(k for k, t in self.receipts.items() if t > self.issue),
            "stations": len(self.histories),
            "ogd_sites": self.inventory,
            "unmatched": sorted(set(self.histories) - self.matched),
            "units": UNITS,
            "valid_hours": pd.concat(self.histories).count().to_dict(),
            "bulletin_dates": [str(t.date()) for t in self.aqi.index],
            "gfs_leads": list(LEADS),
            "weather_rows": len(self.hourly),
            "weather_nulls": int(self.hourly[columns(HOURLY)].isna().sum().sum()),
            "schemas": {k: len(v["features"]) for k, v in models.items()},
            "delays": {d: self.project(d, models)[1] for d in (3, 6)},
        }

    def providers(self, delay, stations):
        """Adapt the immutable, pre-collected data to the Phase 10 provider protocol."""

        def pollution(issue, *, timeout):
            if issue != self.issue:
                raise ValueError("Pollution issue mismatch")
            rows = []
            cutoff = issue - delay * HOUR
            for sid in stations:
                h = self.histories[sid]
                window = h.loc[(h.index >= cutoff - 169 * HOUR) & (h.index < cutoff)]
                # Phase 10 requires measured PM2.5 in every row it stores.
                for start, row in window.dropna(subset=["pm25"]).iterrows():
                    rows.append(
                        {
                            "station": sid,
                            "valid": (start + HOUR).isoformat(),
                            "received": self.receipts[sid].isoformat(),
                            "values": row.dropna().to_dict(),
                        }
                    )
            return rows

        def forecast_weather(issue, *, timeout):
            if issue != self.issue:
                raise ValueError("Weather issue mismatch")
            rows = self.hourly.loc[self.hourly.station_id.isin(stations)]
            return [
                {
                    "station": r.station_id,
                    "valid": r.interval_start_ist.isoformat(),
                    "received": self.receipts["weather"].isoformat(),
                    "init": issue.replace(hour=6, minute=0).isoformat(),
                    "values": r[columns(HOURLY)].to_dict(),
                }
                for _, r in rows.iterrows()
            ]

        return pollution, forecast_weather

    def batch(self, folder, delay, models, sha):
        if any(t > self.issue for t in self.receipts.values()):
            raise ValueError("Late receipts: feasibility only, cannot issue a forecast")
        if datetime.now(UTC) < self.issue:
            raise ValueError("Issue time has not arrived")
        if self.inventory is None or len(self.matched) < MIN_CITY_STATIONS:
            raise ValueError("No verified station inventory")
        joined, coverage = self.project(delay, models)
        stations = coverage["matched_and_complete"]
        if coverage["daily_missing"] or not stations:
            raise ValueError("Incomplete daily or station inputs")
        from phase6a.final import FinalModels

        fitted = FinalModels(ROOT / "data/serving/phase10/phase10a-v1", sha, delay)
        selected = joined[HOURLY].loc[joined[HOURLY].station_id.isin(stations)]
        # Bind resumption to the entire projected batch including bulletin and
        # calendar inputs which the older hourly checkpoint does not store.
        fingerprint = hashlib.sha256(sha.encode())
        for product, frame in ((DAILY, joined[DAILY]), (HOURLY, selected)):
            point, _ = fitted.pair(product)
            fingerprint.update(frame[list(point.spec.features)].to_csv(index=False).encode())
        fingerprint.update(str(sorted(self.receipts.items())).encode())
        key = fingerprint.hexdigest()
        db = folder / f"batch-{key}.db"
        if (folder / "verified.json").exists() and any(p != db for p in folder.glob("batch-*.db")):
            raise ValueError("Unexpected batch fingerprint")

        def infer(snapshot):
            if snapshot["issue"] != self.issue.isoformat() or snapshot["delay"] != delay:
                raise ValueError("Wrong staged issue")

            def predict(product, frame):
                point, _ = fitted.pair(product)
                return point.predict(frame[list(point.spec.features)]).tolist()

            values = predict(HOURLY, selected)
            return {
                "status": "private_experiment",
                "target": str(self.target),
                "issue": snapshot["issue"],
                "delay": delay,
                "manifest_sha256": sha,
                "inputs_sha256": key,
                "latest_receipt": max(self.receipts.values()).isoformat(),
                "daily_aqi": predict(DAILY, joined[DAILY])[0],
                "hourly_pm25_ug_m3": [
                    {"station": sid, "start_ist": start.isoformat(), "value": v}
                    for sid, start, v in zip(
                        selected.station_id, selected.interval_start_ist, values, strict=True
                    )
                ],
                # Persist the actual prediction completion clock in the same transaction.
                "generated_at": datetime.now(UTC).isoformat(),
            }

        report = run_issue(
            db,
            self.target,
            delay,
            stations,
            *self.providers(delay, stations),
            forecast=infer,
        )
        if report["result"]["inputs_sha256"] != key:
            raise ValueError("Batch result fingerprint mismatch")
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=date.fromisoformat, required=True)
    parser.add_argument(
        "--batch",
        type=int,
        choices=[3, 6],
        help="Private inference with this delay, only on timely inputs",
    )
    args = parser.parse_args()
    folder = BASE / str(args.target)
    models, sha = schemas()
    data = Inputs.load(folder, args.target)
    if args.batch:
        result = data.batch(folder, args.batch, models, sha)
    else:
        result = data.audit(models)
    print(json.dumps(result, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
