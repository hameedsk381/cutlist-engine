"""Site progress: tasks, snags, photos and what the client can see."""
from __future__ import annotations

import io
import re
from datetime import timedelta
from types import SimpleNamespace

import pytest
from PIL import Image

from cutlist_engine.saas import site

from test_saas import _auth, _signup, client  # noqa: F401 - pytest fixture

GPS, ORIENTATION, MAKER = 0x8825, 0x0112, 0x010F


def _phone_photo(size=(4000, 3000), kind="JPEG", orientation=None, mode="RGB") -> bytes:
    """A photo as a phone writes it: with the place it was taken, the maker and a comment."""
    image = Image.new(mode, size, (200, 30, 30) if mode == "RGB" else (200, 30, 30, 0))
    exif = Image.Exif()
    exif[MAKER] = "SecretPhone"
    if orientation:
        exif[ORIENTATION] = orientation
    exif.get_ifd(GPS).update({1: "N", 2: (12.0, 58.0, 17.0), 3: "E", 4: (77.0, 35.0, 40.0)})
    out = io.BytesIO()
    image.save(out, kind, exif=exif, **({"comment": b"SecretPlace"} if kind == "JPEG" else {}))
    return out.getvalue()


# ---- photos ----------------------------------------------------------------

def test_the_test_photo_really_has_a_location():
    with Image.open(io.BytesIO(_phone_photo())) as image:
        assert image.getexif().get_ifd(GPS)[2] == (12.0, 58.0, 17.0)


@pytest.mark.parametrize("kind", ["JPEG", "PNG", "WEBP"])
def test_nothing_hidden_survives_in_either_copy(kind):
    for content in site.clean_photo(_phone_photo(kind=kind)):
        with Image.open(io.BytesIO(content)) as image:
            assert image.format == "JPEG" and not dict(image.getexif()) and not image.getexif().get_ifd(GPS)
            assert not {"exif", "comment", "icc_profile", "xmp"} & set(image.info)
        assert b"Secret" not in content and b"Exif" not in content


def test_photos_are_shrunk_and_turned_the_right_way_up():
    full, small = (Image.open(io.BytesIO(c)) for c in site.clean_photo(_phone_photo(orientation=6)))
    assert full.size == (1200, 1600) and small.size == (300, 400)  # taken sideways, shown upright
    tiny = Image.open(io.BytesIO(site.clean_photo(_phone_photo((300, 200)))[0]))
    assert tiny.size == (300, 200)  # never blown up


def test_a_see_through_picture_gets_a_white_ground():
    full = Image.open(io.BytesIO(site.clean_photo(_phone_photo((50, 50), "PNG", mode="RGBA"))[0]))
    assert min(full.getpixel((25, 25))) > 240


@pytest.mark.parametrize("content", [
    b"", b"not a photo", b"<svg onload=alert(1)>", _phone_photo((400, 300))[:900], b"GIF89a" + b"0" * 50, b"0" * (site.UPLOAD_MAX_BYTES + 1),
], ids=["empty", "text", "svg", "cut-off", "gif", "too-big"])
def test_files_that_are_not_photos_are_refused(content):
    with pytest.raises(ValueError):
        site.clean_photo(content)


def test_a_huge_picture_is_refused_before_it_is_unpacked():
    out = io.BytesIO()
    Image.new("1", (11_000, 10_000)).save(out, "PNG")
    assert len(out.getvalue()) < 100_000  # tiny as a file, hundreds of megabytes in memory
    with pytest.raises(ValueError, match="too large"):
        site.clean_photo(out.getvalue())


# ---- the API ---------------------------------------------------------------

@pytest.fixture()
def build(client, monkeypatch):  # noqa: F811
    from cutlist_engine import server

    monkeypatch.setattr(server, "API_TOKEN", "shared-workshop-token")  # as on the live site
    headers = _auth(_signup(client, "site@example.com")["token"])
    job = client.post("/api/client-jobs", json={"name": "Rao home"}, headers=headers).json()["id"]
    site.delete_job_files(job)  # the test database is reset between tests, the storage folder is not
    base = f"/api/client-jobs/{job}"
    url = client.post(f"{base}/share", headers=headers).json()["share_url"]

    def photo(ok=201, content=None, **data):
        answer = client.post(f"{base}/site/photos", files={"file": ("a.jpg", content or _phone_photo((800, 600)), "image/jpeg")},
                             data=data, headers=headers)
        assert answer.status_code == ok, answer.text
        return answer.json()

    def item(**fields):
        answer = client.post(f"{base}/site/items", json={"kind": "task", "title": "Ceiling", **fields}, headers=headers)
        assert answer.status_code == 201, answer.text
        return answer.json()

    return SimpleNamespace(client=client, headers=headers, job=job, base=base, url=url, photo=photo, item=item)


def test_private_things_stay_private_until_shared_and_can_be_taken_back(build):
    c = build.client
    build.item(title="Secret task", who="Ravi")
    build.item(title="Shown <task>", room="Hall", who="Ravi", shared=True, due="2030-01-05")
    hidden = build.photo(caption="Secret mess")["photos"][0]["id"]
    shown = build.photo(caption="Nice ceiling", room="Hall", shared="true")["photos"][0]["id"]

    assert "See the work on site (1 update, 1 photo)" in c.get(build.url).text
    page = c.get(f"{build.url}/progress")
    body = re.sub(r"<style>.*?</style>", "", page.text, flags=re.S)
    assert page.headers["cache-control"] == "no-store" and "Shown &lt;task&gt;" in body and "by 05 Jan 2030" in body and "Nice ceiling" in body
    assert "Secret" not in body and "Ravi" not in body and f"/photos/{hidden}" not in body
    for size in ("full", "small"):
        got = c.get(f"{build.url}/photos/{shown}?size={size}")
        assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg"
        assert c.get(f"{build.url}/photos/{hidden}?size={size}").status_code == 404

    c.put(f"{build.base}/site/photos/{shown}", json={"shared": False}, headers=build.headers)
    assert c.get(f"{build.url}/photos/{shown}").status_code == 404
    c.put(f"{build.base}/site/photos/{shown}", json={"shared": True}, headers=build.headers)
    c.delete(f"{build.base}/share", headers=build.headers)
    assert c.get(f"{build.url}/photos/{shown}").status_code == 404 and c.get(f"{build.url}/progress").status_code == 404


def test_one_job_cannot_reach_anothers_photos(build):
    c = build.client
    photo = build.photo(shared="true")["photos"][0]["id"]
    second = c.post("/api/client-jobs", json={"name": "Two"}, headers=build.headers).json()["id"]
    second_url = c.post(f"/api/client-jobs/{second}/share", headers=build.headers).json()["share_url"]
    assert c.get(f"{second_url}/photos/{photo}").status_code == 404
    assert c.get(f"/api/client-jobs/{second}/site/photos/{photo}", headers=build.headers).status_code == 404
    item = build.item()["items"][0]["id"]
    other = _auth(_signup(c, "other@example.com")["token"])
    for method, path in (("GET", ""), ("POST", "/items"), ("PUT", f"/items/{item}"), ("DELETE", f"/items/{item}"),
                         ("GET", f"/photos/{photo}"), ("PUT", f"/photos/{photo}"), ("DELETE", f"/photos/{photo}")):
        assert c.request(method, f"{build.base}/site{path}", json={}, headers=other).status_code == 404, (method, path)
    assert c.get(f"{build.base}/site/photos/{photo}").status_code == 401


def test_files_go_when_the_photo_the_job_or_the_account_goes(build):
    c, folder = build.client, site.job_dir(build.job)
    first = build.photo()["photos"][0]["id"]
    build.photo()
    assert len(list(folder.iterdir())) == 4
    c.delete(f"{build.base}/site/photos/{first}", headers=build.headers)
    assert len(list(folder.iterdir())) == 2
    c.delete(build.base, headers=build.headers)
    assert not folder.exists()

    job = c.post("/api/client-jobs", json={"name": "Again"}, headers=build.headers).json()["id"]
    c.post(f"/api/client-jobs/{job}/site/photos", files={"file": ("a.jpg", _phone_photo((90, 90)), "image/jpeg")}, headers=build.headers)
    assert site.job_dir(job).exists()
    c.request("DELETE", "/auth/me", data={"password": "workshop123"}, headers=build.headers)
    assert not site.job_dir(job).exists()


def test_photo_space_is_limited_for_the_account(build, monkeypatch):
    build.photo()
    monkeypatch.setenv("CUTLIST_PHOTO_LIMIT_MB", "0.001")
    assert "space is full" in build.photo(ok=422)["detail"]
    view = build.client.get(f"{build.base}/site", headers=build.headers).json()
    assert len(view["photos"]) == 1 and len(list(site.job_dir(build.job).iterdir())) == 2  # nothing half-saved


def test_tasks_are_sorted_ticked_and_marked_late(build):
    yesterday = (site.today() - timedelta(days=1)).isoformat()
    build.item(title="No date")
    build.item(title="Later", due="2030-01-01")
    view = build.item(title="Late", due=yesterday, kind="snag")
    assert [(i["title"], i["late"]) for i in view["items"]] == [("Late", True), ("Later", False), ("No date", False)]
    late = view["items"][0]
    path = f"{build.base}/site/items/{late['id']}"
    done = build.client.put(path, json={**late, "done": True}, headers=build.headers).json()["items"][-1]
    assert done["title"] == "Late" and done["done_on"] == site.today().isoformat() and not done["late"]
    again = build.client.put(path, json={**done, "done": False}, headers=build.headers).json()["items"][0]
    assert again["done_on"] is None and again["late"]


@pytest.mark.parametrize("bad", [{"title": " "}, {"kind": "idea"}, {"due": "soon"}])
def test_bad_tasks_are_refused(build, bad):
    body = {"kind": "task", "title": "x", **bad}
    assert build.client.post(f"{build.base}/site/items", json=body, headers=build.headers).status_code == 422


def test_bad_photos_leave_nothing_behind(build):
    build.photo(ok=422, content=b"not a photo")
    build.photo(ok=422, day="2099-01-01")
    assert not site.job_dir(build.job).exists()


def test_a_quote_page_without_shared_things_has_no_link(build):
    build.item()
    build.photo()
    assert "work on site" not in build.client.get(build.url).text
    assert "nothing to show yet" in build.client.get(f"{build.url}/progress").text
