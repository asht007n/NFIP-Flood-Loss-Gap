"""Pull filtered NFIP extracts from the OpenFEMA v3 API.

Usage:
    python -m pipeline.download            # New York (default)
    python -m pipeline.download NY NJ CT   # several states

What it does, per dataset (claims, policies):
  1. Asks the API how many rows match the state filter.
  2. Pages through them in `id` order with keyset paging
     ($filter=... and id gt <last id>), 10,000 rows per call, as CSV.
     Keyset paging cannot skip or repeat rows the way deep $skip paging can
     if the data shifts during a pull.
  3. Streams the pages into one gzipped CSV with a single header row.
  4. Checks that the row count matches the API's count and ids only increase.
It also fetches the national county penetration-rate file, and writes
data/raw/manifest.json with counts, ids and SHA-256 hashes for every file.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import sys
import time
from datetime import datetime, timezone
from urllib.parse import quote

import requests

from pipeline import config

SAFE = "',()"  # keep OData punctuation readable in the URL


def build_url(entity: str, version: str, params: dict) -> str:
    query = "&".join(f"{k}={quote(str(v), safe=SAFE)}" for k, v in params.items())
    return f"{config.API_BASE}/{version}/{entity}?{query}"


def state_filter(field: str, states: list[str]) -> str:
    parts = [f"{field} eq '{s}'" for s in states]
    return parts[0] if len(parts) == 1 else "(" + " or ".join(parts) + ")"


def get(session: requests.Session, url: str, tries: int = 6) -> requests.Response:
    """GET with exponential backoff on network errors, 429 and 5xx."""
    for attempt in range(tries):
        try:
            r = session.get(url, timeout=180)
        except requests.RequestException as exc:
            err = str(exc)
        else:
            if r.status_code == 200:
                r.encoding = "utf-8"      # OpenFEMA serves UTF-8; don't rely on guessing
                return r
            if r.status_code == 403:
                raise RuntimeError(
                    f"HTTP 403 from FEMA for {url}. This usually means a rate limit "
                    "or a blocked network. Wait and retry later; do not loop."
                )
            if r.status_code not in (429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {r.status_code} for {url}: {r.text[:300]}")
            err = f"HTTP {r.status_code}"
        wait = 2 ** (attempt + 1)
        print(f"  retry {attempt + 1}/{tries} in {wait}s ({err})", flush=True)
        time.sleep(wait)
    raise RuntimeError(f"Giving up on {url}")


def expected_count(session, ds: dict, flt: str) -> int:
    url = build_url(ds["entity"], ds["version"],
                    {"$filter": flt, "$top": 1, "$count": "true", "$select": "id"})
    return int(get(session, url).json()["metadata"]["count"])


def dataset_metadata(session, ds: dict) -> dict:
    """Refresh date and national record count from the OpenFEMA catalog.

    Informational only: a failure here is recorded, never fatal, because it runs
    after a long pull has already succeeded.
    """
    version_number = ds["version"].lstrip("v")
    url = build_url("DataSets", "v1", {
        "$filter": f"name eq '{ds['entity']}' and version eq {version_number}",
        "$select": "name,version,recordCount,lastDataSetRefresh,lastRefresh,dataDictionary",
    })
    try:
        rows = get(session, url, tries=2).json().get("DataSets", [])
    except Exception as exc:  # noqa: BLE001 - metadata is optional
        return {"error": str(exc)}
    return rows[0] if rows else {}


def split_page(text: str) -> tuple[str, str, list[list[str]]]:
    """Return (header line, body text, parsed body rows) for one CSV page."""
    newline = text.find("\n")
    if newline == -1:                       # header only, no trailing newline
        return text.strip(), "", []
    header, body = text[:newline].strip(), text[newline + 1:]
    if body and not body.endswith("\n"):
        body += "\n"
    rows = list(csv.reader(io.StringIO(body)))
    rows = [r for r in rows if r]             # drop blank trailing lines
    return header, body if rows else "", rows


def pull(session, ds: dict, states: list[str], pause: float = config.PAUSE_SECONDS) -> dict:
    flt = state_filter(ds["state_field"], states)
    cols = ds["columns"]
    if cols[0] != "id":
        raise ValueError("id must be the first column (keyset paging reads it)")
    expected = expected_count(session, ds, flt)
    out_path = config.raw_file(ds, states)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    print(f"{ds['entity']} {ds['version']}: {expected:,} rows for {states}", flush=True)

    tmp_path = out_path.with_suffix(".part")
    try:
        rows_written, first_id, last_id, pages = _write_pages(
            session, ds, flt, cols, tmp_path, pause, expected)
    except BaseException:
        tmp_path.unlink(missing_ok=True)    # never leave a half-written file behind
        raise
    tmp_path.replace(out_path)
    print(f"  done: {rows_written:,} rows -> {out_path.name}", flush=True)
    return {
        "file": out_path.name, "entity": ds["entity"], "version": ds["version"],
        "filter": flt, "columns": cols, "expected_rows": expected,
        "rows": rows_written, "first_id": first_id, "last_id": last_id,
        "pages": pages, "sha256": sha256(out_path), "bytes": out_path.stat().st_size,
        "catalog": dataset_metadata(session, ds),
    }


def _write_pages(session, ds, flt, cols, tmp_path, pause, expected) -> tuple:
    """Keyset-page through the API into tmp_path; raise on any inconsistency.

    Returns (rows written, first id, last id, pages).
    """
    rows_written, last_id, first_id, header, pages = 0, 0, None, None, 0
    with gzip.open(tmp_path, "wt", encoding="utf-8", newline="") as fh:
        while True:
            url = build_url(ds["entity"], ds["version"], {
                "$filter": f"{flt} and id gt {last_id}",
                "$orderby": "id",
                "$top": config.PAGE_SIZE,
                "$select": ",".join(cols),
                "$format": "csv",
            })
            page_header, body, rows = split_page(get(session, url).text)
            if header is None:
                header = page_header
                if header.split(",") != cols:
                    raise RuntimeError(f"Unexpected columns: {header}")
                fh.write(header + "\n")
            elif page_header != header:
                raise RuntimeError(f"Header changed mid-pull: {page_header}")
            if not rows:
                break
            ids = [int(r[0]) for r in rows]
            if ids[0] <= last_id or any(b <= a for a, b in zip(ids, ids[1:])):
                raise RuntimeError("ids are not strictly increasing; aborting")
            first_id = ids[0] if first_id is None else first_id
            fh.write(body)
            rows_written += len(rows)
            last_id = ids[-1]
            pages += 1
            if pages % 25 == 0:
                print(f"  {rows_written:,} / {expected:,}", flush=True)
            if len(rows) < config.PAGE_SIZE:
                break
            time.sleep(pause)
    if rows_written != expected:
        raise RuntimeError(f"Wrote {rows_written:,} rows but the API reported {expected:,}")
    return rows_written, first_id, last_id, pages


def pull_penetration(session) -> dict:
    text = get(session, config.PENETRATION_URL).text
    n_rows = len([r for r in csv.reader(io.StringIO(text)) if r]) - 1
    catalog = dataset_metadata(session, {"entity": "NfipResidentialPenetrationRates",
                                         "version": "v1"})
    # The catalog can lag a refresh, so a mismatch is recorded and printed, not fatal.
    warning = None
    if catalog.get("recordCount") not in (None, n_rows):
        warning = (f"Penetration file has {n_rows:,} rows but the catalog reports "
                   f"{catalog['recordCount']:,}")
        print(f"  WARNING: {warning}", flush=True)
    with gzip.open(config.PENETRATION_FILE, "wt", encoding="utf-8", newline="") as fh:
        fh.write(text)
    print(f"Penetration rates: {n_rows:,} county rows", flush=True)
    return {"file": config.PENETRATION_FILE.name, "url": config.PENETRATION_URL,
            "rows": n_rows, "catalog_rows": catalog.get("recordCount"), "warning": warning,
            "sha256": sha256(config.PENETRATION_FILE),
            "bytes": config.PENETRATION_FILE.stat().st_size}


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv: list[str]) -> None:
    states = [s.upper() for s in argv] or config.DEFAULT_STATES
    session = requests.Session()
    session.headers["User-Agent"] = "nfip-flood-loss-gap (portfolio project; github)"
    manifest = {
        "pulled_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "states": states,
        "files": [pull(session, config.CLAIMS, states),
                  pull(session, config.POLICIES, states),
                  pull_penetration(session)],
    }
    config.MANIFEST_FILE.write_text(json.dumps(manifest, indent=2))
    print(f"Manifest -> {config.MANIFEST_FILE}")


if __name__ == "__main__":
    main(sys.argv[1:])
