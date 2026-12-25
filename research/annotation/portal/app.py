"""Два кабинета закрытого исследования; авторизация проверяется при каждом запросе."""

from datetime import datetime, timezone
from functools import wraps
import hashlib
import hmac
import json
from pathlib import Path
import secrets
from urllib.parse import urlsplit

from flask import Flask, jsonify, request, send_file
from werkzeug.exceptions import HTTPException

from . import science, store, workspace
from .store import audit, check, encoded, get_call, now


def stamp():
    return datetime.now(timezone.utc).isoformat()


def body(*keys):
    data = request.get_json()
    check(isinstance(data, dict) and set(data) == set(keys), "Неверные поля запроса")
    return data


def tasks_for(db, expert):
    return db.execute(
        """SELECT t.call,c.group_alias,c.details,
          CASE WHEN f.form IS NOT NULL THEN 'final' WHEN t.draft IS NOT NULL THEN 'draft' ELSE 'assigned' END AS status
        FROM tasks t JOIN calls c ON t.call=c.id
        JOIN grants g ON t.call=g.call AND t.expert=g.expert
        LEFT JOIN primary_forms f ON f.call=t.call AND f.expert=t.expert
        WHERE t.expert=? AND t.active=1 AND c.enabled=1 AND g.expires>?""",
        (expert, now()),
    ).fetchall()


def task_for(db, expert, alias):
    row = db.execute(
        """SELECT t.*,f.form FROM tasks t JOIN calls c ON c.id=t.call
        JOIN grants g ON g.call=t.call AND g.expert=t.expert
        LEFT JOIN primary_forms f ON f.call=t.call AND f.expert=t.expert
        WHERE t.expert=? AND t.call=? AND t.active AND c.enabled AND g.expires>?""",
        (expert, alias, now()),
    ).fetchone()
    check(row, "Назначение недоступно", 404)
    return row


def status(row):
    return (
        "final"
        if row["form"] is not None
        else "draft"
        if row["draft"] is not None
        else "assigned"
    )


def create_app():
    s = store.initialize(store.Settings.load())
    app = Flask(__name__, static_folder="static")
    app.config.update(MAX_CONTENT_LENGTH=64_000)
    static = Path(app.static_folder)
    secure = s.origin.startswith("https://")
    cookie = "__Host-dialoglab" if secure else "dialoglab_session"
    # Cookies на localhost общие для разных портов. Стенд не меняет сессию исследования.
    if s.fixture:
        cookie += "_tech"
    peer_key = secrets.token_bytes(32)

    @app.before_request
    def scope():
        check(
            request.host.lower() == urlsplit(s.origin).netloc.lower(),
            "Неизвестный адрес портала",
            403,
        )
        if request.method == "POST":
            check(
                request.headers.get("Origin") == s.origin,
                "Неверный источник запроса",
                403,
            )
            check(request.is_json, "Нужен JSON", 415)

    @app.after_request
    def headers(r):
        r.headers.update(
            {
                "Cache-Control": "no-store, private",
                "Pragma": "no-cache",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Permissions-Policy": "microphone=(), camera=(), geolocation=()",
                "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; media-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            }
        )
        if secure:
            r.headers["Strict-Transport-Security"] = "max-age=31536000"
        return r

    @app.errorhandler(ValueError)
    def invalid(e):
        return jsonify(error=str(e)), getattr(e, "status", 400)

    @app.errorhandler(HTTPException)
    def http_error(e):
        return jsonify(
            error={
                404: "Страница недоступна",
                413: "Запрос слишком велик",
                416: "Недоступный диапазон",
                400: "Некорректный запрос",
            }.get(e.code, "Запрос отклонён")
        ), e.code

    @app.get("/")
    def page():
        return send_file(static / "index.html")

    @app.get("/api/health")
    def health():
        with store.transaction(s, write=False) as db:
            ready = not bool(db.execute("SELECT closed FROM instance").fetchone()[0])
        return jsonify(service="dialoglab-portal", ready=ready, technical=s.fixture), (
            200 if ready else 503
        )

    def access(role=None, *, write=False):
        def decorate(fn):
            @wraps(fn)
            def run(**kwargs):
                key = request.cookies.get(cookie, "")
                check(len(key) == 43 and key.isascii(), "Требуется вход", 401)
                session_hash = store.digest(key)
                csrf = store.digest("csrf:" + key)
                with store.transaction(s, write or request.method == "POST") as db:
                    user = db.execute(
                        """SELECT p.code,p.role FROM sessions t JOIN people p ON p.code=t.person
                        WHERE t.digest=? AND t.expires>? AND p.active=1 AND (SELECT closed FROM instance)=0""",
                        (session_hash, now()),
                    ).fetchone()
                    check(user, "Сеанс завершён. Получите новое приглашение.", 401)
                    check(role is None or user["role"] == role, "Доступ закрыт", 403)
                    if request.method == "POST":
                        check(
                            hmac.compare_digest(
                                request.headers.get("X-CSRF", "").encode(),
                                csrf.encode(),
                            ),
                            "Проверка сеанса не пройдена",
                            403,
                        )
                    return fn(db, user, **kwargs)

            return run

        return decorate

    @app.post("/api/login")
    def login():
        code = body("code")["code"]
        check(
            isinstance(code, str) and len(code) <= 128 and code.isascii(),
            "Неверный код",
            401,
        )
        peer = hmac.new(
            peer_key, (request.remote_addr or "").encode(), hashlib.sha256
        ).hexdigest()
        with store.transaction(s) as db:
            db.execute("DELETE FROM login_limits WHERE since<?", (now() - 300,))
            throttle = db.execute(
                "SELECT failures FROM login_limits WHERE peer=?", (peer,)
            ).fetchone()
            check(
                not throttle or throttle[0] < 30,
                "Слишком много попыток. Повторите через пять минут.",
                429,
            )
            db.execute("DELETE FROM sessions WHERE expires<=?", (now(),))
            db.execute("DELETE FROM invites WHERE expires<=?", (now(),))
            match = db.execute(
                """SELECT i.person FROM invites i JOIN people p ON p.code=i.person WHERE i.digest=?
                  AND p.active=1 AND (SELECT closed FROM instance)=0""",
                (store.digest(code),),
            ).fetchone()
            if not match:
                db.execute(
                    "INSERT INTO login_limits VALUES(?,?,1) ON CONFLICT(peer) DO UPDATE SET failures=failures+1",
                    (peer, now()),
                )
                audit(db, "anonymous", "login_denied")
                return jsonify(error="Приглашение недействительно или истекло"), 401
            db.execute("DELETE FROM invites WHERE person=?", (match[0],))
            token = secrets.token_urlsafe(32)
            db.execute(
                "INSERT INTO sessions VALUES(?,?,?)",
                (store.digest(token), match[0], now() + 43200),
            )
            audit(db, match[0], "login")
        r = jsonify(ok=True)
        r.set_cookie(
            cookie,
            token,
            max_age=43200,
            secure=secure,
            httponly=True,
            samesite="Strict",
            path="/",
        )
        return r

    @app.get("/api/me")
    @access()
    def me(db, user):
        return jsonify(
            user=dict(user), csrf=store.digest("csrf:" + request.cookies[cookie])
        )

    @app.post("/api/logout")
    @access()
    def logout(db, user):
        body()
        db.execute(
            "DELETE FROM sessions WHERE digest=?",
            (store.digest(request.cookies[cookie]),),
        )
        audit(db, user["code"], "logout")
        r = jsonify(ok=True)
        r.delete_cookie(cookie, secure=secure, httponly=True, samesite="Strict")
        return r

    @app.get("/api/tasks")
    @access("expert")
    def tasks(db, user):
        result = []
        for r in tasks_for(db, user["code"]):
            c = json.loads(r["details"])
            result.append(
                dict(
                    id=r["call"],
                    group=r["group_alias"],
                    contact=c["contact"],
                    duration=c["duration"],
                    status=r["status"],
                )
            )
        # Vary group order between reviewers, retain the original contact order within each group.
        result.sort(
            key=lambda t: (store.digest(user["code"] + t["group"]), t["contact"])
        )
        return jsonify(tasks=result)

    @app.get("/api/tasks/<alias>")
    @access("expert")
    def task(db, user, alias):
        row = task_for(db, user["code"], alias)
        record = (
            json.loads(row["form"])["records"][alias]
            if row["form"]
            else json.loads(row["draft"])
            if row["draft"]
            else None
        )
        return jsonify(
            package=json.loads(row["package"]),
            record=record,
            revision=row["revision"],
            status=status(row),
            workspace=workspace.get(db, alias, user["code"]),
        )

    @app.get("/audio/<alias>")
    @access("expert", write=True)
    def audio(db, user, alias):
        task_for(db, user["code"], alias)
        c = get_call(db, alias)
        audit(db, user["code"], "audio", alias)
        return send_file(
            s.home / "media" / (c["media_sha256"] + ".wav"),
            mimetype="audio/wav",
            download_name="contact.wav",
            conditional=True,
            etag=False,
        )

    @app.post("/api/tasks/<alias>/<action>")
    @access("expert")
    def save(db, user, alias, action):
        check(action in ("draft", "final"), "Неизвестное действие", 404)
        row = task_for(db, user["code"], alias)
        submitted = request.get_json()
        has_tools = isinstance(submitted, dict) and "workspace" in submitted
        data = (
            body("revision", "record", "workspace")
            if has_tools
            else body("revision", "record")
        )
        check(row["form"] is None, "Первичная оценка уже зафиксирована", 409)
        check(
            type(data["revision"]) is int and data["revision"] == row["revision"],
            "Есть более свежая версия. Откройте запись заново.",
            409,
        )
        pkg = json.loads(row["package"])
        workspace.put(
            db,
            alias,
            user["code"],
            data,
            round(pkg["calls"][0]["duration"] * 1000),
            action == "final",
        )
        if action == "final":
            raw = science.final_form(pkg, data["record"], stamp())
            db.execute(
                "INSERT INTO primary_forms VALUES(?,?,?,?)",
                (alias, user["code"], raw, row["package"]),
            )
            draft = None
        else:
            science.validate_draft(pkg, data["record"])
            draft = encoded(data["record"])
        db.execute(
            "UPDATE tasks SET revision=revision+1,draft=? WHERE call=? AND expert=?",
            (draft, alias, user["code"]),
        )
        audit(db, user["code"], action, alias)
        return jsonify(revision=row["revision"] + 1, status=action)

    @app.get("/api/admin")
    @access("coordinator")
    def admin(db, user):
        experts = [
            {"code": r[0], "active": bool(r[1])}
            for r in db.execute(
                "SELECT code,active FROM people WHERE role='expert' ORDER BY code"
            )
        ]
        calls = []
        for row in db.execute("SELECT id FROM calls ORDER BY original_group,original"):
            c = get_call(db, row[0])
            grants = (
                [
                    r[0]
                    for r in db.execute(
                        "SELECT expert FROM grants WHERE call=? AND expires>? ORDER BY expert",
                        (row[0], now()),
                    )
                ]
                if c["enabled"]
                else []
            )
            calls.append(
                dict(
                    id=row[0],
                    call_id=c["call_id"],
                    group=c["case_group"],
                    contact=c["contact"],
                    duration=c["duration"],
                    eligible=grants,
                    locked=c["locked"],
                    assignments=[dict(a) for a in store.assignments(db, row[0])],
                    finalized=bool(
                        db.execute(
                            "SELECT 1 FROM decisions WHERE call=?", (row[0],)
                        ).fetchone()
                    ),
                )
            )
        return jsonify(experts=experts, calls=calls)

    @app.post("/api/admin/<action>")
    @access("coordinator")
    def people_or_assignment(db, user, action):
        check(
            action in ("experts", "invite", "revoke", "assign", "unassign"),
            "Неизвестное действие",
            404,
        )
        assignment = action in ("assign", "unassign")
        data = body("expert", "id") if assignment else body("expert")
        expert = data["expert"]
        check(
            store.valid_code(expert),
            "Укажите псевдоним эксперта (буквы, цифры, дефис или подчёркивание)",
        )
        p = db.execute("SELECT * FROM people WHERE code=?", (expert,)).fetchone()
        if action == "experts":
            check(p is None, "Этот код занят", 409)
            db.execute("INSERT INTO people(code,role) VALUES(?,'expert')", (expert,))
        else:
            check(p and p["role"] == "expert", "Эксперт не найден", 404)
        if action in ("experts", "invite"):
            token = store.invite(db, expert)
            audit(db, user["code"], action, expert)
            return jsonify(invite=token)
        if action == "revoke":
            store.forget_access(db, expert)
            db.execute("UPDATE people SET active=0 WHERE code=?", (expert,))
        else:
            alias = data["id"]
            check(isinstance(alias, str), "Неверное назначение")
            c = get_call(db, alias)
            row = db.execute(
                "SELECT active FROM tasks WHERE call=? AND expert=?", (alias, expert)
            ).fetchone()
            if action == "assign":
                check(
                    p["active"] and c["enabled"] and not c["locked"],
                    "Запись закрыта для новых назначений",
                    409,
                )
                check(
                    db.execute(
                        "SELECT 1 FROM grants WHERE call=? AND expert=? AND expires>?",
                        (alias, expert, now()),
                    ).fetchone(),
                    "Допуск для этого получателя отсутствует или истёк",
                    403,
                )
                if row:
                    db.execute(
                        "UPDATE tasks SET active=1 WHERE call=? AND expert=?",
                        (alias, expert),
                    )
                else:
                    snapshot = db.execute(
                        "SELECT package FROM tasks WHERE call=? LIMIT 1", (alias,)
                    ).fetchone()
                    if snapshot:
                        pkg = json.loads(snapshot["package"])
                        pkg["expert"] = expert
                    else:
                        pkg = science.package(c, expert)
                    db.execute(
                        "INSERT INTO tasks(call,expert,package) VALUES(?,?,?)",
                        (alias, expert, encoded(pkg).encode()),
                    )
            else:
                check(row, "Назначение отсутствует", 404)
                db.execute(
                    "UPDATE tasks SET active=0 WHERE call=? AND expert=?",
                    (alias, expert),
                )
        audit(
            db, user["code"], action, expert + ("/" + data["id"] if assignment else "")
        )
        return jsonify(ok=True)

    @app.get("/api/admin/cases/<alias>")
    @access("coordinator", write=True)
    def case(db, user, alias):
        c = get_call(db, alias)
        ready = store.may_reveal(store.assignments(db, alias))
        primaries = store.primary_data(db, alias) if ready else []
        pkg = (
            json.loads(primaries[0]["package"])
            if ready
            else science.package(c, user["code"])
        )
        values = {}
        entries = []
        if ready:
            store.lock_case(db, alias, user["code"])
            forms = [json.loads(r["form"]) for r in primaries]
            view = science.comparison(forms)
            values = {
                k: list(dict.fromkeys(v["values"].values()))
                for k, v in view["fields"].items()
            }
            entries = [
                dict(expert=f["expert"], record=f["records"][alias]) for f in forms
            ]
        decision = db.execute(
            "SELECT document FROM decisions WHERE call=?", (alias,)
        ).fetchone()
        return jsonify(
            ready=ready,
            entries=entries,
            values=values,
            decision=json.loads(decision[0]) if decision else None,
            roles=pkg["roles"],
            skills=pkg["skills"],
            outcomes=pkg["outcomes"],
        )

    @app.post("/api/admin/cases/<alias>/decision")
    @access("coordinator")
    def decision(db, user, alias):
        c = get_call(db, alias)
        check(
            store.may_reveal(store.assignments(db, alias)),
            "Сначала завершите независимый этап",
            409,
        )
        check(
            not db.execute("SELECT 1 FROM decisions WHERE call=?", (alias,)).fetchone(),
            "Решение уже зафиксировано",
            409,
        )
        data = body("values", "rationale", "method")
        forms = [json.loads(row["form"]) for row in store.primary_data(db, alias)]
        dec = science.decide(
            forms,
            data["values"],
            data["rationale"],
            user["code"],
            data["method"],
            stamp(),
            duration=c["duration"],
        )
        store.lock_case(db, alias, user["code"])
        db.execute("INSERT INTO decisions VALUES(?,?)", (alias, encoded(dec)))
        audit(db, user["code"], "decision", alias)
        return jsonify(decision=dec)

    @app.get("/api/admin/timing")
    @access("coordinator", write=True)
    def export_timing(db, user):
        return send_file(
            workspace.timing_export(db, user["code"]),
            mimetype="application/zip",
            as_attachment=True,
            download_name="DialogLab-timing.zip",
            etag=False,
        )

    @app.get("/api/admin/export")
    @access("coordinator", write=True)
    def export(db, user):
        from .archive import research_export

        stream = research_export(db, user["code"])
        return send_file(
            stream,
            mimetype="application/zip",
            as_attachment=True,
            download_name="DialogLab-expert-export.zip",
            etag=False,
        )

    return app
