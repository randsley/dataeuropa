import json

import pytest
from hosts import skip_if_host_down

import dataeuropa as de
from dataeuropa.client import _bbox_params, _build_facets, pick_lang, summarise_dataset


def test_pick_lang():
    assert pick_lang({"pt": "olá", "en": "hi"}, "pt") == "olá"
    assert pick_lang({"pt": "olá", "en": "hi"}, "fr") == "hi"
    assert pick_lang({"de": "hallo"}, "fr") == "hallo"
    assert pick_lang(None) is None


def test_build_facets():
    f = _build_facets({"catalog": ["a"]}, country=["PT", "ES"], hvd=True, format="CSV", license=None)
    assert f == {"catalog": ["a"], "country": ["pt", "es"], "is_hvd": ["true"], "format": ["CSV"]}
    assert _build_facets(None) is None


def test_summarise_dataset():
    d = {"id": "x", "title": {"en": "T"}, "country": {"id": "pt"}, "catalog": {"id": "c"},
         "distributions": [{"format": {"id": "CSV"}}, {"format": {"id": "JSON"}}, {}],
         "landing_page": [{"resource": "http://lp"}]}
    s = summarise_dataset(d)
    assert s["formats"] == ["CSV", "JSON"] and s["n_distributions"] == 3
    assert s["landing_page"] == "http://lp" and s["country"] == "pt"


def test_bbox_params():
    assert _bbox_params((20, 59.7, 31.6, 70.1)) == {
        "bboxMinLon": 20.0, "bboxMinLat": 59.7, "bboxMaxLon": 31.6, "bboxMaxLat": 70.1}
    for bad in [(1, 2, 3), (1, 2, 3, 4, 5), ("a", 1, 2, 3), (10, 0, 5, 1), (0, 10, 1, 5),
                (-200, 0, 0, 1), (0, 0, 1, 95)]:
        with pytest.raises(ValueError):
            _bbox_params(bad)


live = pytest.mark.live


@live
def test_live_search_and_dataset():
    df = de.search_datasets("water", country="pt", format="CSV", limit=3, as_dataframe=False)
    assert 0 < len(df) <= 3
    did = df[0]["id"]
    ds = de.get_dataset(did)
    assert ds["id"] == did
    dist = de.distributions(did, as_dataframe=False)
    assert dist and "url" in dist[0]
    assert de.get_rdf(did).startswith("PREFIX") or "@prefix" in de.get_rdf(did)


@live
def test_live_facets_count_scroll():
    fv = de.facet_values("country", top=5)
    assert len(fv) == 5
    assert de.count("water", country="de") > 0
    rows = list(de.iter_datasets("water", country="mt", max_results=1200, page_size=500))
    assert len({r["id"] for r in rows}) == len(rows) > 0


@live
def test_live_sparql():
    t = de.sparql("SELECT (COUNT(?s) AS ?n) WHERE { ?s a <http://www.w3.org/ns/dcat#Dataset> }")
    assert int(t["n"][0]) > 1_000_000
    assert de.sparql("ASK { ?s ?p ?o }") is True


def test_sparql_sends_get(monkeypatch):
    # data.europa.eu refuses POST on /sparql (HTTP 403).
    import requests

    import dataeuropa.client as client
    sent = []

    def send(self, request, **kw):
        sent.append(request)
        r = requests.Response()
        r.status_code, r._content = 200, b'{"head": {}, "boolean": true}'
        return r
    monkeypatch.setattr(requests.Session, "send", send)
    assert client.sparql("ASK { ?s ?p 'a&b+c' }") is True
    (req,) = sent
    assert req.method == "GET" and req.body is None
    assert requests.utils.unquote(req.url.replace("+", " ")) == client.SPARQL_URL + "?query=ASK { ?s ?p 'a&b+c' }"
    assert req.headers["Accept"] == "application/sparql-results+json"


@live
def test_live_bbox_filters():
    # Overlap match: a box over Finland returns fewer records than no box, and more than none.
    total = de.count()
    n = de.count(bbox=(20, 59.7, 31.6, 70.1))
    assert 0 < n < total


# ---------------------------------------------------------------- load_distribution (offline)

FILES = __import__("pathlib").Path(__file__).resolve().parents[2] / "fixtures" / "files"


@pytest.fixture
def fake_download(monkeypatch, tmp_path):
    """Make download() copy a local file instead of fetching the URL (the URL's last part names it)."""
    import shutil
    import dataeuropa.client as client

    def fake(url_or_row, dest=None, **kw):
        url = url_or_row if isinstance(url_or_row, str) else url_or_row["url"]
        name = url.rsplit("/", 1)[-1].split("?", 1)[0]
        src = FILES / name if (FILES / name).exists() else tmp_path / name
        shutil.copy(src, dest)
        return str(dest)
    monkeypatch.setattr(client, "download", fake)
    return tmp_path


@pytest.mark.skipif(not FILES.exists(), reason="fixtures folder not available")
def test_load_distribution_reads_by_detected_format(fake_download):
    df = de.load_distribution({"url": "https://x.example/semicolon.csv", "format": "CSV"})
    assert list(df.columns) == ["city", "population", "share"] and len(df) == 2
    df = de.load_distribution("https://x.example/table.parquet")             # from the URL extension
    assert list(df.columns) == ["id", "value", "label"]
    df = de.load_distribution("https://x.example/table.xlsx", sheet="Second")
    assert list(df["k"]) == ["x", "y"]
    df = de.load_distribution("https://x.example/wrapped.json", format="json")
    assert list(df["code"]) == ["PT", "ES"]


def test_load_distribution_refuses_what_it_cannot_read(fake_download):
    with pytest.raises(ValueError, match="service"):
        de.load_distribution({"url": "https://x.example/wms", "format": "WMS_SRVC"})
    with pytest.raises(ValueError, match="archive"):
        de.load_distribution({"url": "https://x.example/get", "format": "CSV", "media_type": "application/zip"})
    with pytest.raises(ValueError, match="cannot tell"):
        de.load_distribution("https://x.example/data")
    with pytest.raises(ValueError, match="format must be"):
        de.load_distribution("https://x.example/a.csv", format="shapefile")
    with pytest.raises(ValueError, match="no URL"):
        de.load_distribution({"url": None})
    (fake_download / "page.csv").write_text("<!DOCTYPE html><html><body>Landing page</body></html>")
    with pytest.raises(ValueError, match="HTML page"):
        de.load_distribution("https://x.example/page.csv")
    (fake_download / "zipped.csv").write_bytes(b"PK\x03\x04rest-of-zip")
    with pytest.raises(ValueError, match="archive"):
        de.load_distribution("https://x.example/zipped.csv")
    (fake_download / "list.json").write_text("[1, 2, 3]")
    with pytest.raises(ValueError, match="not a table"):
        de.load_distribution("https://x.example/list.json")


@live
def test_live_load_distribution():
    # A small, dated Latin-1 CSV with semicolons on data.gouv.fr (2018 budget of a French commune).
    dist = de.distributions("5be153fa8b4c417561300530")
    df = de.load_distribution(dist[dist.format == "CSV"].iloc[0])
    assert len(df) > 0 and "Dépenses" in df.columns


# ---------------------------------------------------------------- checksums

def test_checksum_normalised():
    from dataeuropa.client import _checksum
    assert _checksum({"algorithm": "SHA-256", "checksum_value": " AB12 "}) == ("sha256", "ab12")
    assert _checksum({"algorithm": "http://spdx.org/rdf/terms#checksumAlgorithm_sha1",
                      "checksum_value": "x"}) == ("sha1", "x")
    assert _checksum({"checksum_value": "0" * 40}) == ("sha1", "0" * 40)
    assert _checksum({"checksum_value": "not-a-hash"}) == (None, "not-a-hash")
    assert _checksum({"checksum_value": ""}) == (None, None)
    assert _checksum(None) == (None, None)


class _FakeResponse:
    def __init__(self, url, body):
        self.url, self.body, self.status_code, self.headers = url, body, 200, {}

    def iter_content(self, chunk):
        yield self.body

    def close(self):
        pass


@pytest.fixture
def fake_http(monkeypatch):
    """Make download() fetch the bytes of fixtures/files/<last part of the URL>."""
    import dataeuropa.client as client

    if not FILES.exists():
        pytest.skip("fixtures folder not available")

    class Session:
        def get(self, url, **kw):
            return _FakeResponse(url, (FILES / url.rsplit("/", 1)[-1]).read_bytes())
    monkeypatch.setattr(client, "_get_session", lambda: Session())


def test_download_verifies_checksum(fake_http, tmp_path):
    from dataeuropa.client import _file_hash
    good = _file_hash(FILES / "comma.csv", "sha1")
    row = {"url": "https://x.example/comma.csv", "checksum": good, "checksum_algorithm": "sha1"}
    assert de.download(row, tmp_path).endswith("comma.csv")

    bad = dict(row, checksum="0" * 40)
    with pytest.raises(ValueError, match="checksum mismatch"):
        de.download(bad, tmp_path / "bad.csv")
    assert not (tmp_path / "bad.csv").exists()                      # deleted
    assert de.download(bad, tmp_path / "kept.csv", verify=False)     # kept when asked
    # Nothing to check with: no checksum, or an algorithm it cannot compute.
    assert de.download(dict(row, checksum=None, checksum_algorithm=None), tmp_path / "a.csv")
    assert de.download(dict(row, checksum="1a2b", checksum_algorithm="crc"), tmp_path / "b.csv")


def test_download_name_stays_in_folder(fake_http, monkeypatch, tmp_path):
    # A hostile Content-Disposition cannot place the file outside the destination folder.
    import dataeuropa.client as client
    orig = client._get_session

    def session_with(cd):
        s = orig()

        class S:
            def get(self, url, **kw):
                r = s.get(url, **kw)
                r.headers = {"content-disposition": cd}
                return r
        return S()
    for cd, name in [('attachment; filename="../../evil.csv"', "evil.csv"),
                     ("attachment; filename=/tmp/abs.csv; size=1", "abs.csv"),
                     ('attachment; filename=".."', "download")]:
        monkeypatch.setattr(client, "_get_session", lambda cd=cd: session_with(cd))
        path = de.download("https://x.example/comma.csv", tmp_path)
        assert path == str(tmp_path / name) and (tmp_path / name).exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["abs.csv", "download", "evil.csv"]


def test_load_distribution_verifies_checksum(fake_http):
    row = {"url": "https://x.example/semicolon.csv", "format": "CSV",
           "checksum": "0" * 32, "checksum_algorithm": "md5"}
    with pytest.raises(ValueError, match="checksum mismatch"):
        de.load_distribution(row)


@live
def test_live_download_checksum(tmp_path):
    # A 2 MB CSV on dados.gov.pt whose distribution carries a SHA-1 checksum.
    dist = de.distributions("68c2be5c43136b247fe74d41")
    row = dist[dist.checksum_algorithm == "sha1"].iloc[0]
    skip_if_host_down(row.url)
    assert de.download(row, tmp_path)


def test_download_needs_dest():
    # No default: nothing is written to the working directory unless asked
    with pytest.raises(TypeError, match="dest"):
        de.download("https://example.org/x.csv")


def test_load_distribution_refuses_pages():
    with pytest.raises(ValueError, match="web page"):
        de.load_distribution({"url": "https://example.org/dataset/1", "format": "HTML"})


@pytest.mark.skipif(not FILES.exists(), reason="fixtures folder not available")
def test_distributions_files_only(monkeypatch):
    import dataeuropa.client as client
    record = json.loads((FILES.parent / "responses" / "edge_cases.json").read_text(encoding="utf-8"))["dataset"]
    monkeypatch.setattr(client, "get_dataset", lambda *a, **k: record)
    every = de.distributions("x", as_dataframe=False)
    files = de.distributions("x", files_only=True, as_dataframe=False)
    assert {r["kind"] for r in every} == {"file", "service", "unknown", "none"}
    assert [r["id"] for r in files] == [r["id"] for r in every if r["kind"] == "file"]


@live
def test_live_files_only():
    # A dataset whose distributions include WMS/WFS services as well as files.
    every = de.distributions("3b26eacb-825d-4bf9-9ef2-9278c4a481ad")
    files = de.distributions("3b26eacb-825d-4bf9-9ef2-9278c4a481ad", files_only=True)
    assert 0 < len(files) < len(every) and set(files.kind) == {"file"}
