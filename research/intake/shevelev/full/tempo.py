import base64
import subprocess
import sys

from capture import wavebytes

data = subprocess.check_output(
    [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        "-",
        "-af",
        "atempo=" + str(float(sys.argv[1])),
        "-f",
        "s16le",
        "-",
    ],
    input=base64.b64decode(sys.stdin.read()),
)
print(base64.b64encode(wavebytes(data)).decode())
