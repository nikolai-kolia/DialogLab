"""Проверка содержимого Windows ZIP в PowerShell 7 на выделенной Linux-машине с Docker.

По умолчанию не запускается в unittest. Не заменяет запуск BAT на самом Windows.
Создаёт новый проект на 127.0.0.1:8789. Тестовые тома и журналы не удаляются.
"""

import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from test_portal_flow import Visitor

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.annotation.portal.windows.package import build, OUT

URL = "http://127.0.0.1:8789"
TOKEN = re.compile(r"(?m)^[a-zA-Z0-9_-]{43}$")


def unpack(data, root):
    root.mkdir(exist_ok=False)
    with ZipFile(BytesIO(data)) as z:
        assert not z.testzip()
        assert all((root / p).resolve().is_relative_to(root) for p in z.namelist())
        z.extractall(root)
    lines = (root / "SHA256SUMS.txt").read_text().splitlines()
    assert len(lines) == 30
    for line in lines:
        h, name = line.split("  ")
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == h


def run(shell):
    if sys.platform != "linux" or not __debug__:
        raise RuntimeError("Только изолированный тест в Linux с включёнными проверками")
    os.umask(0o077)
    payload = OUT.read_bytes()
    assert payload == build()
    root = Path(
        tempfile.mkdtemp(dir=OUT.parent.parent / "checks", prefix="Запуск ZIP ")
    ).resolve()
    bad = root / "Повреждение"
    normal = root / "Проверенная копия"
    unpack(payload, bad)
    unpack(payload, normal)
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("DOCKER_", "COMPOSE_"))
    }
    env.update(POWERSHELL_TELEMETRY_OPTOUT="1", POWERSHELL_UPDATECHECK="Off")
    counters = []

    def script(action, *, location=normal, negative=False, no_invite=False):
        cmd = [
            shell,
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(location / "local.ps1"),
            "-NoBrowser",
            "-LinuxTest",
            "-Action",
            action,
        ]
        if no_invite:
            cmd.append("-NoInvite")
        proc = subprocess.run(cmd, text=True, capture_output=True, timeout=360, env=env)
        codes = TOKEN.findall(proc.stdout)
        # Не записывать stdout и одноразовые коды в отчёт.
        counters.append((action, proc.returncode, len(codes)))
        if negative:
            assert proc.returncode == 1 and not codes
        elif proc.returncode:
            raise RuntimeError("Смотрите закрытую диагностику. Действие " + action)
        return codes

    def diagnostic(folder):
        path = max((folder / "private").glob("*/diagnose-*.json"))
        return json.loads(path.read_text(encoding="utf-8-sig"))

    def check_rejection(stage):
        script("start", location=bad, negative=True)
        status = diagnostic(bad)
        assert not status["ok"] and status["phase"] == stage
        return status

    sample = bad / "runtime/portal/static/style.css"
    original = sample.read_bytes()
    sample.write_bytes(b"damaged test package")
    assert not check_rejection("integrity")["docker"]
    sample.write_bytes(original)  # Только временная распаковка.
    script("diagnose")
    status = diagnostic(normal)
    assert status["port"] == "free" and status["distribution"] == "verified"
    try:
        # Вариант локального Codex Desktop без выдачи кода.
        assert not script("start", no_invite=True)
        visitor = Visitor(URL)
        assert visitor.ok("/api/health").json()["technical"]
        for path in ("/api/tasks", "/api/admin", "/api/admin/timing"):
            assert visitor.request(path).status == 401
        assert check_rejection("port")["port"] == "busy"
        (token,) = script("start")
        visitor.login(token)
        admin = visitor.ok("/api/admin").json()
        assert len(admin["calls"]) == 1 and not admin["experts"]
        assert admin["calls"][0]["call_id"] == "TECH-01"
        assert not script("start")
        assert visitor.ok("/api/admin").json() == admin
        (fresh,) = script("access")
        assert fresh != token and visitor.request("/api/me").status == 401
        visitor.login(fresh)
        assert visitor.ok("/api/admin").json() == admin
        script("backup")
        (backup,) = (normal / "private").glob("*/backups/*.zip")
        digest = hashlib.sha256(backup.read_bytes()).hexdigest()
        assert Path(str(backup) + ".sha256").read_text().split() == [
            digest,
            backup.name,
        ]
        script("stop")
        script("diagnose")
        assert diagnostic(normal)["port"] == "free"
        assert not script("start")
        assert visitor.ok("/api/admin").json() == admin
        visitor.ok("/api/logout", {})
    finally:
        script("stop")
    return dict(
        platform="LinuxTest",
        package_sha256=hashlib.sha256(payload).hexdigest(),
        calls=counters,
        port_conflict=True,
        damaged_blocked=True,
        backup_verified=True,
        restored_isolated=True,
        restart_persistent=True,
        coordinator_reissued=True,
        real_data=False,
        stopped=True,
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pwsh", default=shutil.which("pwsh"))
    opt = ap.parse_args()
    if not opt.pwsh:
        ap.error("Нужен PowerShell 7")
    print(json.dumps(run(opt.pwsh)))
