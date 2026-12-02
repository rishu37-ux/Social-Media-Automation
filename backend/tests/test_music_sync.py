"""Music catalog tool: licence filtering and the add flow, against a fake Commons API."""
import json
import shutil
import subprocess

import httpx
import pytest

from app.pipeline import music_sync as ms


@pytest.mark.parametrize("name,kind", [
    ("Public domain", "public_domain"), ("CC0", "public_domain"), ("PD-self", "public_domain"),
    ("CC BY 4.0", "attribution"), ("CC BY 3.0", "attribution"), ("CC-BY-2.0", "attribution"),
])
def test_accepted_licences(name, kind):
    assert ms.classify_licence(name) == kind


@pytest.mark.parametrize("name", ["CC BY-SA 4.0", "CC BY-NC 4.0", "CC BY-ND 3.0", "CC BY-NC-SA 3.0", "GFDL", "", "All rights reserved"])
def test_rejected_licences(name):
    with pytest.raises(ms.LicenceRejected):
        ms.classify_licence(name)


def meta(licence, url="https://upload.example/x.ogg"):
    return {"query": {"pages": [{"title": "File:Calm Piano.ogg", "imageinfo": [{
        "url": url, "mime": "application/ogg", "extmetadata": {
            "LicenseShortName": {"value": licence}, "LicenseUrl": {"value": "https://creativecommons.org/licenses/by/4.0"},
            "Artist": {"value": '<a href="//x">Jane Composer</a>'}, "ObjectName": {"value": "Calm Piano"},
        }}]}]}}


@pytest.fixture
def ogg(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    path = tmp_path / "tone.ogg"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
                    "-c:a", "libvorbis", str(path)], check=True)
    return path.read_bytes()


def client_for(licence, audio=b""):
    downloads = []

    def handler(req: httpx.Request):
        if req.url.host == "commons.wikimedia.org":
            assert req.headers["user-agent"] == ms.HEADERS["User-Agent"]
            return httpx.Response(200, json=meta(licence))
        downloads.append(str(req.url))
        return httpx.Response(200, content=audio)
    return httpx.Client(transport=httpx.MockTransport(handler)), downloads


def test_add_cc_by_track_with_credit(tmp_path, ogg):
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps([{"file": "music/example.mp3", "mood": "calm", "duration_s": 150,
                                    "license": "Replace with the exact licence"}]))
    client, downloads = client_for("CC BY 4.0", ogg)
    entry = ms.add("Calm Piano.ogg", "calm", client=client, catalog=catalog, track_dir=tmp_path / "tracks")
    assert entry["file"] == "music/calm-piano.mp3" and 2.5 < entry["duration_s"] < 3.5
    assert entry["artist"] == "Jane Composer" and entry["license"].startswith("CC BY 4.0")
    assert entry["attribution"].startswith('Music: "Calm Piano" by Jane Composer, CC BY 4.0')
    assert (tmp_path / "tracks" / "calm-piano.mp3").exists()
    assert [e["file"] for e in json.loads(catalog.read_text())] == ["music/calm-piano.mp3"]  # placeholder dropped


def test_rejected_licence_downloads_nothing(tmp_path):
    catalog = tmp_path / "catalog.json"
    catalog.write_text("[]")
    client, downloads = client_for("CC BY-SA 4.0")
    with pytest.raises(ms.LicenceRejected):
        ms.add("Calm Piano.ogg", "calm", client=client, catalog=catalog, track_dir=tmp_path / "tracks")
    assert downloads == [] and json.loads(catalog.read_text()) == []
