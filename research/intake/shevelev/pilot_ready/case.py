"""Одна закрытая гипотеза T01. Контроль PCM до любой записи."""

import os
import subprocess
from collections import Counter
import numpy as np
from .clips import (
    AREA,
    INP,
    MASTER,
    ROOT,
    SPECS,
    decode,
    excerpt,
    mask,
    pcm,
    require,
    sha,
    wav,
)
from .intervals import compare_findings, duration, inside, subtract
from .sources import (
    BOUNDARY_SHA,
    SCREEN_SHA,
    VERSION,
    OLD_VERSION,
    dump,
    from_owner,
    keep,
    read,
    sources,
)

A = [35050, 43950]
B = [35050, 41000]
PROTECTED = [37800, 38800]
DELTA = [B[1], A[1]]
TOTAL = 46530


def signal(x):
    """Спектральная доля после вычитания среднего с окном Ханна. Не VAD."""
    x = np.asarray(x, dtype=np.float64)

    def db(amplitude):
        return round(float(20 * np.log10(amplitude / 32768)), 3) if amplitude else None

    y = (x - x.mean()) * np.hanning(len(x))
    power = np.abs(np.fft.rfft(y)) ** 2
    freq = np.fft.rfftfreq(len(x), 1 / 16000)
    total = power.sum()
    return dict(
        samples=len(x),
        nonzero=int(np.count_nonzero(x)),
        rms_dbfs=db(np.sqrt((x * x).mean())),
        peak_dbfs=db(abs(x).max()),
        band_300_3400_pct=round(
            float(100 * power[(freq >= 300) & (freq <= 3400)].sum() / total), 3
        )
        if total
        else None,
    )


def measure(src, prior, candidate):
    raw, old, new = [np.frombuffer(b, dtype="<i2") for b in (src, prior, candidate)]
    require(len(raw) == len(old) == len(new) == TOTAL * 16, "Длина PCM")

    def region(span):
        a, b = span
        idx = np.zeros(len(raw), bool)
        idx[a * 16 : b * 16] = True
        return idx

    old_mask, active, secret, delta = map(region, [A, B, PROTECTED, DELTA])
    require(
        np.array_equal(old_mask & ~active, delta) and not (secret & ~active).any(),
        "Геометрия",
    )
    changed = old != new
    diff = dict(
        old_mask_samples=int(old_mask.sum()),
        new_mask_samples=int(active.sum()),
        fixed_sensitive_samples=int(secret.sum()),
        eligible_samples=int(delta.sum()),
        actual_changed=int(changed.sum()),
        unchanged_zero_in_delta=int((delta & ~changed & (new == 0)).sum()),
        changed_outside=int((changed & ~delta).sum()),
        old_nonzero_under_mask=int(np.count_nonzero(old[old_mask])),
        new_nonzero_under_mask=int(np.count_nonzero(new[active])),
        sensitive_nonzero=int(np.count_nonzero(new[secret])),
        old_vs_master_outside=int(((raw != old) & ~old_mask).sum()),
        new_vs_master_outside=int(((raw != new) & ~active).sum()),
    )
    for k in (
        "changed_outside",
        "old_nonzero_under_mask",
        "new_nonzero_under_mask",
        "sensitive_nonzero",
        "old_vs_master_outside",
        "new_vs_master_outside",
    ):
        require(diff[k] == 0, "Ошибка сигнала " + k)
    require(
        diff["actual_changed"] + diff["unchanged_zero_in_delta"]
        == diff["eligible_samples"],
        "Дельта",
    )
    diff["allowed_change_ms"] = DELTA
    diff["allowed_change_samples"] = [x * 16 for x in DELTA]
    diff["first_changed_sample"] = (
        int(np.flatnonzero(changed)[0]) if changed.any() else None
    )
    diff["last_changed_sample"] = (
        int(np.flatnonzero(changed)[-1]) if changed.any() else None
    )
    return diff


def review_receipts():
    info = read(AREA / "evidence/audio-review.json")
    diagnostics = AREA / "local/asr.json"
    require(
        sha(diagnostics.read_bytes()) == info["asr_control"]["sha256"], "ASR изменён"
    )
    record = read(diagnostics)
    checked = {}
    for item in info["examined"]:
        f = AREA / "evidence" / item["receipt"]
        require(
            f.name == item["receipt"] and sha(f.read_bytes()) == item["sha256"],
            "Журнал фрагментов",
        )
        check = read(f)
        stamp = check.pop("presented_utc")
        tag = check["tag"]
        _, actual = excerpt(tag)
        require(
            check == actual and stamp.endswith(" UTC") and tag not in checked,
            "Другая проба " + tag,
        )
        checked[tag] = {**check, "presented_utc": stamp}
    require(set(checked) == set(SPECS), "Неполный журнал")
    for tag, trial in record["trials"].items():
        require(checked[tag]["wav_sha256"] == trial["wav_sha256"], "Другая проба ASR")
    require(
        info["windows_ms"] == [checked[t]["span_ms"] for t in ("first", "second")],
        "Окна прослушивания",
    )
    return dict(
        info,
        receipts=checked,
        ASR={k: v for k, v in record.items() if k != "trials"},
        asr_trial_tags=sorted(record["trials"]),
    )


def technical(data):
    t = data["rows"]["T01"]
    r = data["records"]["T01"]
    m = data["masks"]["records"]["T01"]
    proposal = data["proposal"]["records"]["T01"]
    meta = read(INP / "record.json")
    flac = ROOT / meta["paths"][0]
    require(
        meta["frames"] == [[0, 2051973]]
        and meta["hz"] == 44100
        and meta["sha"]
        == r["sha"]
        == [t["sha256"]]
        == [m["qc_source_flac_sha256"]]
        == [sha(flac.read_bytes())]
        and m["record_sha256"] == t["record_sha256"]
        and m["wav_sha256"] == t["wav_sha256"] == proposal["wav_sha256"]
        and m["case_group"] == r["group"]
        and m["call_id"] == r["id"]
        and m["masks_ms"] == r["masks"] == [A]
        and m["duration_ms"] == t["duration_ms"] == TOTAL,
        "Проверка T01",
    )
    require(
        [35050, 40900] in [x["option_ms"] for x in proposal["notes"]],
        "Предложение S2-edges",
    )
    src = decode(flac, 0, 2051973)
    require(
        src == pcm((INP / "0.wav").read_bytes())
        and sha(src) == MASTER == r["input_pcm_sha256"],
        "Сдвиг шкалы",
    )
    old = from_owner(t)
    blob = wav(mask(src, *B))
    new = pcm(blob)
    checks = measure(src, pcm(old), new)
    evidence = review_receipts()
    require(
        sha(blob) == evidence["receipts"]["whole"]["wav_sha256"],
        "Прослушана другая версия",
    )
    hits = [f for f in r["findings"] if not f["located_elsewhere"]]
    exposed = [f for f in hits if inside([f["span"]], [DELTA])]
    require(
        {h["reason"] for h in exposed} == {"reply"}
        and any(
            (h["layer"], h["n"], h["span"]) == ("B", 20, [40210, 43950])
            for h in exposed
        ),
        "Затронута дополнительная причина",
    )
    non_reply = max(h["span"][1] for h in hits if h["reason"] != "reply")
    require(non_reply <= B[1], "Край открывает прямое срабатывание")
    seller = inside(
        [[u["start"], u["end"]] for u in r["turns"] if u["role"] == "seller"], [DELTA]
    )
    client = inside(
        [[u["start"], u["end"]] for u in r["turns"] if u["role"] == "client"], [DELTA]
    )
    windows = evidence["windows_ms"]
    policy = t["timing_policy"]
    require(
        not policy["speed"] and not policy["comment"] and r["bounds"] == [[0, TOTAL]],
        "Режим T01",
    )
    future = subtract(r["bounds"], [B])
    strict = subtract(future, policy["caution"])
    effect = dict(
        before_ms=A[1] - A[0],
        after_ms=B[1] - B[0],
        released_signal_ms=duration([DELTA]),
        seller_turn_overlap=seller,
        seller_turn_ms=duration(seller),
        client_turn_overlap=client,
        two_turns_ms=duration(inside(seller, client)),
        heard_response_windows=windows,
        heard_windows_ms=duration(windows),
        both_methods_ms=duration(inside(windows, seller)),
        net_voiced_ms=None,
        old_availability=t["obs"],
        new_availability=None,
        limitation="Длительность окон с ответом не равна времени артикуляции. Это не прирост баллов или установленная полнота финала.",
        old_strict_ms=duration(policy["strict"]),
        new_strict_ms=duration(strict),
    )
    info = dict(
        format="WAV PCM16 LE, 16000 Hz, mono",
        duration_ms=TOTAL,
        samples=len(new) // 2,
        raw_overlap=compare_findings(hits, [A]),
        findings=hits,
        causes=Counter(v["reason"] for v in hits),
        returned_alerts=exposed,
        last_non_reply_end_ms=non_reply,
        explanation="reply в слое B для окна 20 добавляет 3300 мс после 40430 мс и по 220 мс с краёв. Это защитное правило. Оно не подтверждает наличие личных данных во всём ответе.",
        measurements=[],
        effect=effect,
    )
    for span in (PROTECTED, A, B, DELTA, *windows, [42390, 44020], [43950, TOTAL]):
        a, b = span
        info["measurements"].append(
            dict(
                span_ms=span,
                **{
                    name: signal(np.frombuffer(x[a * 32 : b * 32], "<i2"))
                    for name, x in (("source", src), ("A", pcm(old)), ("B", new))
                },
            )
        )
    channels = [
        np.frombuffer(
            decode(flac, 0, 2051973, i)[DELTA[0] * 32 : DELTA[1] * 32], "<i2"
        ).astype(float)
        for i in [0, 1]
    ]
    info["channels"] = dict(
        span_ms=DELTA,
        correlation=round(float(np.corrcoef(*channels)[0, 1]), 6),
        left=signal(channels[0]),
        right=signal(channels[1]),
    )
    current = dict(
        file="T01-B.wav",
        call_id=m["call_id"],
        case_group=m["case_group"],
        duration_ms=TOTAL,
        parts_ms=m["parts_ms"],
        masks_ms=[B],
        masked_ms=duration([B]),
        priority_ms=[DELTA],
        protected_ms=[PROTECTED],
        wav_bytes=len(blob),
        wav_sha256=sha(blob),
        pcm16_sha256=sha(new),
        qc_source_flac_sha256=r["sha"][0],
        parent_record_sha256=t["record_sha256"],
        open_ms=future,
        caution_ms=policy["caution"],
        strict_ms=strict,
    )
    mapping = dict(
        version=VERSION,
        parent=OLD_VERSION,
        dl_full_1_lock=r["parent"],
        purpose="Только личная проверка новой Б. В QC не импортировать как подтверждение. Разрешений нет.",
        format=data["masks"]["format"],
        intervals=data["masks"]["intervals"],
        rule=data["masks"]["rule"],
        records={"T01": current},
    )
    lineage = dict(
        code="T01",
        version=VERSION,
        date_utc="2026-12-25",
        base_commit="90bc2377e8d8edc05e650b66890e03101ea43fd1",
        dl_full_1=r["parent"],
        v2_and_pair=data["receipt"],
        pair_sha256=data["files"]["pins"]["pair"],
        base_sources=data["masks"]["source_sha256"],
        old_version=OLD_VERSION,
        old_record=m,
        old_proposals_sha256=BOUNDARY_SHA,
        prior_options_not_applied=proposal["notes"],
        screen_code_sha256=SCREEN_SHA,
        ffmpeg=subprocess.check_output(["ffmpeg", "-version"], text=True).splitlines()[
            0
        ],
        decode="atrim=start_sample=0:end_sample=2051973,aresample=16000 -ac 1 -f s16le",
        source_pcm_sha256=MASTER,
        new_wav_sha256=sha(blob),
        copy_for_owner_only=True,
        eligible_for_release=False,
        hearing_log_sha256=sha((AREA / "evidence/audio-review.json").read_bytes()),
    )
    diff = dict(
        code="T01",
        old=OLD_VERSION,
        new=VERSION,
        from_wav=sha(old),
        to_wav=sha(blob),
        before=[A],
        after=[B],
        removed_time_ms=0,
        protection_required_ms=[PROTECTED],
        **checks,
    )
    return {
        "T01-B.wav": blob,
        **{
            k + ".json": dump(v)
            for k, v in {
                "MASKS": mapping,
                "PROVENANCE": lineage,
                "DIFF": diff,
                "TECHNICAL": info,
                "LISTENING": evidence,
            }.items()
        },
    }


if __name__ == "__main__":
    os.umask(0o077)
    for name, b in technical(sources()).items():
        keep(AREA / "work/case" / name, b)
        print(name, len(b), sha(b))
