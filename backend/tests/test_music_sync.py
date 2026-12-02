"""Music library: licence filtering and the Commons flow, against a fake Commons API."""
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


def test_commons_cc_by_track_with_credit(tmp_path, ogg):
    client, downloads = client_for("CC BY 4.0", ogg)
    fields, mp3 = ms.commons_track("Calm Piano.ogg", "calm", client, tmp_path)
    assert mp3.exists() and 2.5 < fields["duration_s"] < 3.5
    assert fields["artist"] == "Jane Composer" and fields["license"].startswith("CC BY 4.0")
    assert fields["attribution"].startswith('Music: "Calm Piano" by Jane Composer, CC BY 4.0')
    assert fields["source_page"] == "https://commons.wikimedia.org/wiki/File:Calm_Piano.ogg"


def test_rejected_licence_downloads_nothing(tmp_path):
    client, downloads = client_for("CC BY-SA 4.0")
    with pytest.raises(ms.LicenceRejected):
        ms.commons_track("Calm Piano.ogg", "calm", client, tmp_path)
    assert downloads == []


def test_non_audio_upload_rejected(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    bad = tmp_path / "notes.txt"
    bad.write_text("not audio")
    with pytest.raises(ValueError):
        ms.to_mp3(bad, tmp_path / "out.mp3")
