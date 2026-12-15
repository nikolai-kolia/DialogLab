"""Private operator verification. No transcripts are printed or put into Git."""

import zipfile

from align_full import SEED
from assemble import FORMAT
from capture import BASE, DATA, PILOT, ROOT, W, digest, enc, read, require, sha
from summary import audit_journal


def audit():
    folder = W / "delivery"
    release = read(folder / "release.json")
    doc = read(folder / release["lock"][:12] / "Full/machine.json")
    records = doc["records"]
    require(
        doc.pop("lock") == release["lock"] == digest(enc(doc))
        and doc["format"] == FORMAT
        and doc["seed"] == SEED,
        "Invalid version",
    )
    require(
        sha(ROOT / "data/raw/shevelev_delivery/DialogLab_Shevelev_Audio.zip")
        == read(DATA / "shevelev_delivery_receipt.json")["archive_sha256"],
        "Source ZIP",
    )
    require(
        sha(PILOT / "delivery/DialogLab-Astra-Offline.zip")
        == "2dd844377fc5c6e8de2489a49ee4af98fd99b3cfb4bf5b78b80f64a0a8630f18",
        "Pilot archive",
    )
    require(
        all(
            sha(folder / f) == h
            for f, h in (release["files"] | read(folder / "split.json")).items()
        ),
        "Distribution changed",
    )
    baseline = ROOT / "data/interim/shevelev" / BASE.name / "manual/revisions.sqlite3"
    require(
        sha(baseline)
        == "90f693a24c16ea1b2ccb0604f81b9c96d5bceb5cf655c47378cec01e49e5169a",
        "Check changed owner database before reproducing this snapshot",
    )
    require(
        {r["code"] for r in records} == set(read(W / "index.json"))
        and not doc["missing"],
        "Incomplete",
    )
    priority = [
        (r["code"], w["pilot_id"])
        for r in records
        for w in r["windows"]
        if w.get("pilot") == "priority"
    ]
    require(
        len(set(priority)) == 31
        and sum(w.get("pilot") == "sample" for r in records for w in r["windows"]) == 6,
        "Lost pilot",
    )
    with zipfile.ZipFile(folder / "DialogLab-Full.zip") as archive:
        require(archive.testzip() is None, "Bad CRC")
        require(
            {n for n in archive.namelist() if n.startswith("audio/")}
            == {r["media"]["path"] for r in records if r["kind"] != "calibration"},
            "Wrong audio set",
        )
        for r in records:
            if r["media"]:
                require(
                    digest(archive.read(r["media"]["path"])) == r["media"]["sha256"],
                    "Media hash",
                )
    print(
        "Owner baseline and previous pilot unchanged. ZIP, samples, media and locks OK."
    )
    print(audit_journal(records))
    return records


if __name__ == "__main__":
    audit()
