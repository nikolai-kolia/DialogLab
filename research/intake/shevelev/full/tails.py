"""Last 2 s including any fractional millisecond in original InfoBay files."""

import base64
import sys
import wave

from capture import W, digest, log, read, require, save, sha, wavebytes


def endings():
    for code, r in read(W / "index.json").items():
        if r["kind"] != "calibration":
            continue
        for ch, h in enumerate(r["sha"]):
            file = W / "input" / code / f"{ch}.wav"
            require(sha(file) == h, "Source drift")
            with wave.open(str(file)) as f:
                end = f.getnframes()
                n = max(0, end - 16 * r["bounds"][-1][1])
                if not n:
                    continue
                f.setpos(end - 32000)
                raw = f.readframes(32000)
                info = {
                    "source": h,
                    "channel": ch,
                    "extra_frames": n,
                    "nonzero": any(raw[-2 * n :]),
                    "start_frame": end - 32000,
                    "end_frame": end,
                    "sha": digest(wavebytes(raw)),
                }
                yield r, info, wavebytes(raw)


if __name__ == "__main__":
    for r, info, clip in endings():
        if sys.argv[1] == "play":
            print(
                r["code"],
                info["channel"],
                info["extra_frames"],
                info["nonzero"],
                base64.b64encode(clip).decode(),
            )
        elif sys.argv[1] == "record":
            out = W / "tails" / f"{r['code']}_{info['channel']}.json"
            save(out, info)
            log(
                r,
                "pcm_tail",
                out,
                intervals=[[info["start_frame"], info["end_frame"]]],
                unit="frame",
                next="include_in_audit",
            )
