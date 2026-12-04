"""The downloader against a fake OpenFEMA API (no network)."""

import csv
import gzip
import io
import re

import pytest

from pipeline import config, download


class FakeResponse:
    def __init__(self, text="", payload=None, status=200):
        self.text, self._payload, self.status_code = text, payload, status

    def json(self):
        return self._payload


class FakeAPI:
    """Serves `rows` with OData-style keyset paging: id gt N, orderby id, top K."""

    def __init__(self, columns, rows, reported_count=None, page_size=3):
        self.columns, self.rows, self.urls = columns, rows, []
        self.reported = len(rows) if reported_count is None else reported_count
        self.page_size = page_size

    def get(self, url, timeout=None):
        self.urls.append(url)
        if "/DataSets?" in url:
            return FakeResponse(payload={"DataSets": [{"name": "x", "recordCount": 99}]})
        if "%24count" in url or "$count=true" in url:
            return FakeResponse(payload={"metadata": {"count": self.reported}})
        last = int(re.search(r"id%20gt%20(\d+)", url).group(1))
        page = [r for r in self.rows if int(r[0]) > last][: self.page_size]
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(self.columns)
        w.writerows(page)
        return FakeResponse(text=buf.getvalue())


@pytest.fixture()
def small(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "RAW_DIR", tmp_path)
    monkeypatch.setattr(config, "PAGE_SIZE", 3)
    ds = {"entity": "NfipClaims", "version": "v3", "state_field": "state",
          "columns": ["id", "state", "floodEvent"]}
    return ds


def read_back(path):
    with gzip.open(path, "rt", newline="") as fh:
        return list(csv.reader(fh))


def test_keyset_paging_writes_every_row_once(small):
    # 7 rows with gaps in the ids; a comma inside a quoted field
    rows = [[str(i), "NY", f"Event, part {i}"] for i in (3, 5, 9, 10, 11, 20, 21)]
    api = FakeAPI(small["columns"], rows)
    info = download.pull(api, small, ["NY"], pause=0)
    out = read_back(config.raw_file(small, ["NY"]))
    assert out[0] == small["columns"]
    assert out[1:] == rows
    assert info["rows"] == 7 and info["first_id"] == 3 and info["last_id"] == 21
    # pages of 3: ids 3,5,9 -> 10,11,20 -> 21 (short page, stop)
    gts = [int(m) for u in api.urls for m in re.findall(r"id%20gt%20(\d+)", u)]
    assert gts == [0, 9, 20]


def test_exact_multiple_of_page_size_stops_on_empty_page(small):
    rows = [[str(i), "NY", ""] for i in range(1, 7)]
    api = FakeAPI(small["columns"], rows)
    assert download.pull(api, small, ["NY"], pause=0)["rows"] == 6


def test_count_mismatch_fails_and_leaves_no_file(small):
    rows = [[str(i), "NY", ""] for i in range(1, 5)]
    api = FakeAPI(small["columns"], rows, reported_count=5)
    with pytest.raises(RuntimeError, match="API reported 5"):
        download.pull(api, small, ["NY"], pause=0)
    assert not config.raw_file(small, ["NY"]).exists()


def test_multi_state_filter_and_url_encoding():
    assert download.state_filter("state", ["NY"]) == "state eq 'NY'"
    assert download.state_filter("state", ["NY", "NJ"]) == "(state eq 'NY' or state eq 'NJ')"
    url = download.build_url("NfipClaims", "v3", {"$filter": "state eq 'NY' and id gt 0", "$top": 10})
    assert url == ("https://www.fema.gov/api/open/v3/NfipClaims?"
                   "$filter=state%20eq%20'NY'%20and%20id%20gt%200&$top=10")


def test_split_page_handles_header_only_and_missing_newline():
    assert download.split_page("id,state") == ("id,state", "", [])
    header, body, rows = download.split_page("id,state\n1,NY")
    assert header == "id,state" and body == "1,NY\n" and rows == [["1", "NY"]]


def test_raw_file_names():
    assert config.raw_file(config.CLAIMS, ["NY"]).name == "nfip_claims_v3_NY.csv.gz"
    assert config.raw_file(config.POLICIES, ["NY", "CT"]).name == "nfip_policies_v3_CT-NY.csv.gz"
