"""Authenticated dashboard API + static Next.js console hosting for the Molt RSI loop.

The legacy inline HTML page, its ``/api/state`` feed and the ``MOLT_UI=legacy`` switch were removed
in F2-3. The console is the static export under ``web/out``; read endpoints are under ``/api/v1/*``
and authenticated write endpoints (seed editing, steward chat, loop start/stop, version rollback,
user/menu management) require a logged-in console session.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import api, auth, console_actions, doctor, runtime_settings, summary
from .config import Settings
from .ledger import SCHEMA_VERSION, Ledger


def _user_from_request(settings: Settings, request: Request) -> dict[str, Any] | None:
    token = request.cookies.get(auth.COOKIE_NAME, "")
    if not token:
        header = request.headers.get("authorization", "")
        if header.lower().startswith("bearer "):
            token = header[7:].strip()
    if not token:
        return None
    led = Ledger(settings.ledger_path)
    try:
        auth.ensure_defaults(led)
        return auth.get_session_user(led, token)
    finally:
        led.close()


def _can_write(user: dict[str, Any] | None) -> bool:
    return bool(user and user.get("role") in ("admin", "operator"))


def web_out_dir(settings: Settings) -> Path:
    return Path(settings.repo_root) / "web" / "out"


def _console_missing() -> JSONResponse:
    return JSONResponse(
        {
            "error": {
                "code": "console_not_built",
                "message": "web/out is missing; build the console with `npm run build` in web/",
            }
        },
        status_code=503,
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.load()
    try:
        auth.ensure_defaults_for_settings(settings.ledger_path)
    except Exception:
        pass
    app = FastAPI(title="Molt dashboard", version=summary.PRODUCT_VERSION)
    if os.environ.get("MOLT_DEV_CORS", "") == "1":
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
            allow_methods=["GET"],
            allow_headers=["*"],
        )

    out_dir = web_out_dir(settings)
    index_file = out_dir / "index.html"
    if (out_dir / "_next").is_dir():
        app.mount("/_next", StaticFiles(directory=str(out_dir / "_next")), name="next-assets")

    @app.get("/")
    def index() -> Response:
        if not index_file.is_file():
            return _console_missing()
        return FileResponse(str(index_file))

    @app.get("/health")
    def health() -> dict[str, object]:
        return {"ok": True}

    @app.get("/api/health")
    def api_health() -> dict[str, object]:
        return {"ok": True, "service": "molt-dashboard", "schema_version": SCHEMA_VERSION}

    @app.get("/api/v1/summary")
    def api_summary(request: Request) -> Response:
        ws = request.query_params.get("workspace") or None
        payload = summary.collect_summary(settings, workspace=ws)
        etag = summary.summary_etag(payload)
        headers = {"ETag": etag, "Cache-Control": "no-store"}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        body = summary.dumps_body(payload)
        return Response(content=body, media_type="application/json", headers={**headers, "Content-Type": "application/json; charset=utf-8"})

    @app.get("/api/ready")
    def api_ready() -> JSONResponse:
        report = doctor.ready()
        return JSONResponse(report, status_code=200 if report["ok"] else 503)

    def _json(payload: dict[str, Any]) -> Response:
        return Response(
            content=json.dumps(payload, ensure_ascii=False),
            media_type="application/json",
            headers={"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"},
        )

    def _error(code: str, message: str, status_code: int = 404) -> JSONResponse:
        return JSONResponse({"error": {"code": code, "message": message}}, status_code=status_code)

    def _int_param(raw: str | None) -> int | None:
        if raw is None or raw == "":
            return None
        try:
            return int(raw)
        except ValueError:
            return None

    @app.get("/api/v1/requirements")
    def api_requirements(request: Request) -> Response:
        params = request.query_params
        return _json(
            api.list_requirements(
                settings,
                status=params.get("status") or None,
                priority=params.get("priority") or None,
                node=params.get("node") or None,
                source=params.get("source") or None,
                q=params.get("q") or None,
                workspace=params.get("workspace") or None,
                limit=_int_param(params.get("limit")),
                offset=_int_param(params.get("offset")),
            )
        )

    @app.get("/api/v1/requirements/{req_id}")
    def api_requirement(req_id: str) -> Response:
        try:
            return _json(api.get_requirement(settings, req_id))
        except api.NotFound as exc:
            return _error("not_found", str(exc))

    @app.get("/api/v1/tasks")
    def api_tasks(request: Request) -> Response:
        params = request.query_params
        return _json(
            api.list_tasks(
                settings,
                status=params.get("status") or None,
                req_id=params.get("req_id") or None,
                role=params.get("role") or None,
                workspace=params.get("workspace") or None,
                limit=_int_param(params.get("limit")),
                offset=_int_param(params.get("offset")),
            )
        )

    @app.get("/api/v1/role")
    def api_role_detail(request: Request) -> Response:
        try:
            return _json(
                api.get_role_detail(
                    settings,
                    request.query_params.get("name", ""),
                    request.query_params.get("workspace") or None,
                )
            )
        except api.NotFound as exc:
            return _error("not_found", str(exc))

    @app.get("/api/v1/role/log")
    def api_role_log(request: Request) -> Response:
        params = request.query_params
        try:
            return _json(
                api.get_role_log(
                    settings,
                    params.get("name", ""),
                    _int_param(params.get("lines")),
                    params.get("workspace") or None,
                )
            )
        except api.NotFound as exc:
            return _error("not_found", str(exc))

    @app.get("/api/v1/role/trace")
    def api_role_trace(request: Request) -> Response:
        params = request.query_params
        try:
            return _json(
                api.get_role_trace(
                    settings,
                    params.get("name", ""),
                    _int_param(params.get("limit")),
                    _int_param(params.get("task")),
                    params.get("workspace") or None,
                )
            )
        except api.NotFound as exc:
            return _error("not_found", str(exc))

    @app.get("/api/v1/tasks/{task_id}")
    def api_task(task_id: int) -> Response:
        try:
            return _json(api.get_task(settings, task_id))
        except api.NotFound as exc:
            return _error("not_found", str(exc))

    @app.get("/api/v1/tasks/{task_id}/trace")
    def api_task_trace(task_id: int) -> Response:
        try:
            return _json(api.get_task_trace(settings, task_id))
        except api.NotFound as exc:
            return _error("not_found", str(exc))

    @app.get("/api/v1/tasks/{task_id}/artifacts/{name}")
    def api_task_artifact(task_id: int, name: str) -> Response:
        try:
            return _json(api.read_artifact(settings, task_id, name))
        except api.NotFound as exc:
            return _error("not_found", str(exc))

    @app.get("/api/v1/events")
    def api_events(request: Request) -> Response:
        params = request.query_params
        return _json(
            api.list_events(
                settings,
                actor=params.get("actor") or None,
                action=params.get("action") or None,
                entity=params.get("entity") or None,
                workspace=params.get("workspace") or None,
                before_id=_int_param(params.get("before_id")),
                after_id=_int_param(params.get("after_id")),
                limit=_int_param(params.get("limit")),
            )
        )

    @app.get("/api/v1/features")
    def api_features(request: Request) -> Response:
        wid = request.query_params.get("workspace") or "self"
        from . import workshop as workshop_mod

        try:
            sc = workshop_mod.scoped_settings(settings, wid)
        except (workshop_mod.WorkshopError, ValueError) as exc:
            return _error("not_found", str(exc), 404)
        return _json(api.get_features(sc, workspace=wid))

    @app.get("/api/v1/seed")
    def api_seed(request: Request) -> Response:
        wid = request.query_params.get("workspace") or "self"
        from . import workshop as workshop_mod

        try:
            sc = workshop_mod.scoped_settings(settings, wid)
        except (workshop_mod.WorkshopError, ValueError) as exc:
            return _error("not_found", str(exc), 404)
        return _json(api.get_seed(sc, workspace=wid))

    @app.get("/api/v1/versions")
    def api_versions(request: Request) -> Response:
        wid = request.query_params.get("workspace") or "self"
        from . import workshop as workshop_mod

        try:
            sc = workshop_mod.scoped_settings(settings, wid)
        except (workshop_mod.WorkshopError, ValueError) as exc:
            return _error("not_found", str(exc), 404)
        return _json(api.list_versions(sc, workspace=wid))

    @app.get("/api/v1/versions/changelog")
    def api_version_changelog(request: Request) -> Response:
        return _json(api.get_version_changelog(settings, request.query_params.get("version", "")))

    @app.get("/api/v1/knowledge")
    def api_knowledge(request: Request) -> Response:
        params = request.query_params
        return _json(
            api.list_knowledge(
                settings,
                kind=params.get("kind") or None,
                workspace=params.get("workspace") or None,
                limit=_int_param(params.get("limit")),
                offset=_int_param(params.get("offset")),
            )
        )

    @app.get("/api/v1/ops")
    def api_ops() -> Response:
        return _json(api.get_ops(settings))

    @app.get("/api/v1/sources")
    def api_sources(request: Request) -> Response:
        wid = request.query_params.get("workspace") or "self"
        from . import workshop as workshop_mod

        try:
            sc = workshop_mod.scoped_settings(settings, wid)
        except (workshop_mod.WorkshopError, ValueError) as exc:
            return _error("not_found", str(exc), 404)
        payload = api.get_sources(sc, workspace=wid)
        payload["workspace"] = wid
        return _json(payload)

    @app.patch("/api/v1/sources")
    async def api_sources_update(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if not _can_write(user):
            return _error("forbidden", "operator or admin role required", 403)
        body = await _read_json(request)
        wid = str(body.get("workspace") or request.query_params.get("workspace") or "self")
        from . import world as world_mod
        from . import workshop as workshop_mod

        try:
            workshop_mod.scoped_settings(settings, wid)
        except (workshop_mod.WorkshopError, ValueError) as exc:
            return _error("not_found", str(exc), 404)
        updates: dict[str, Any] = {}
        if "github_watchlist" in body:
            updates["github_watchlist"] = body.get("github_watchlist")
        if "arxiv_queries" in body:
            updates["arxiv_queries"] = body.get("arxiv_queries")
        if not updates:
            return _error("validation_error", "github_watchlist or arxiv_queries is required", 400)
        try:
            entry = world_mod.set_source_overrides(settings.state_dir, wid, **updates)
        except ValueError as exc:
            return _error("validation_error", str(exc), 400)
        # New sources must take effect on the next fetch, not after the world cache TTL.
        cache_path = (
            settings.state_dir / "world_cache.json"
            if wid == "self"
            else settings.state_dir / f"world_cache.{wid}.json"
        )
        try:
            if cache_path.is_file():
                cache_path.unlink()
        except OSError:
            pass
        led = Ledger(settings.ledger_path)
        try:
            led.audit(
                    user["username"],
                    "world_sources_updated",
                    f"workspace:{wid}",
                    {
                        "github_watchlist": entry.get("github_watchlist", []),
                        "arxiv_queries": entry.get("arxiv_queries", []),
                    },
                    workspace_id=wid,
                )
        finally:
            led.close()
        sc = workshop_mod.scoped_settings(settings, wid)
        payload = api.get_sources(sc, workspace=wid)
        payload.update({"ok": True, "workspace": wid})
        return _json(payload)

    # --- system settings (1.2.0) ------------------------------------------------

    @app.get("/api/v1/settings")
    def api_settings_get(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        led = Ledger(settings.ledger_path)
        try:
            payload = runtime_settings.list_settings(led)
        finally:
            led.close()
        payload["role"] = user.get("role", "")
        return _json(payload)

    @app.put("/api/v1/settings")
    async def api_settings_update(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if user.get("role") != "admin":
            return _error("forbidden", "admin role required", 403)
        body = await _read_json(request)
        updates = body.get("updates") if isinstance(body.get("updates"), dict) else None
        led = Ledger(settings.ledger_path)
        try:
            try:
                changed = runtime_settings.update_settings(led, updates or {}, user["username"])
            except runtime_settings.SettingsError as exc:
                return _error("validation_error", str(exc), 400)
            payload = runtime_settings.list_settings(led)
        finally:
            led.close()
        payload.update({"ok": True, "changed": changed, "role": user.get("role", "")})
        return _json(payload)

    @app.post("/api/v1/settings/reset")
    async def api_settings_reset(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if user.get("role") != "admin":
            return _error("forbidden", "admin role required", 403)
        body = await _read_json(request)
        keys = body.get("keys") if isinstance(body.get("keys"), list) else None
        led = Ledger(settings.ledger_path)
        try:
            try:
                changed = runtime_settings.reset_settings(led, keys, user["username"])
            except runtime_settings.SettingsError as exc:
                return _error("validation_error", str(exc), 400)
            payload = runtime_settings.list_settings(led)
        finally:
            led.close()
        payload.update({"ok": True, "changed": changed, "role": user.get("role", "")})
        return _json(payload)

    # --- auth / console session ------------------------------------------------

    def _me_payload(user: dict[str, Any]) -> dict[str, Any]:
        led = Ledger(settings.ledger_path)
        try:
            menus = auth.list_menus(led, enabled_only=True)
        finally:
            led.close()
        return {"schema_version": auth.AUTH_SCHEMA_VERSION, "user": user, "menus": menus}

    async def _read_json(request: Request) -> dict[str, Any]:
        try:
            raw = await request.json()
        except Exception:
            return {}
        return raw if isinstance(raw, dict) else {}

    @app.post("/api/auth/login")
    async def auth_login(request: Request) -> Response:
        body = await _read_json(request)
        username = str(body.get("username") or "").strip()
        password = str(body.get("password") or "")
        led = Ledger(settings.ledger_path)
        try:
            auth.ensure_defaults(led)
            user = auth.authenticate(led, username, password)
            if user is None:
                return _error("invalid_credentials", "invalid username or password", 401)
            token = auth.create_session(led, user["username"])
            led.audit(user["username"], "login", f"user:{user['username']}", {"role": user["role"]})
            payload = _me_payload(user)
            payload["ok"] = True
        finally:
            led.close()
        response = JSONResponse(payload)
        response.set_cookie(
            auth.COOKIE_NAME,
            token,
            httponly=True,
            samesite="lax",
            max_age=auth.SESSION_TTL_SECONDS,
            path="/",
        )
        return response

    @app.get("/api/auth/me")
    def auth_me(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        return JSONResponse(_me_payload(user))

    @app.post("/api/auth/logout")
    def auth_logout(request: Request) -> Response:
        token = request.cookies.get(auth.COOKIE_NAME, "")
        if token:
            led = Ledger(settings.ledger_path)
            try:
                auth.delete_session(led, token)
            finally:
                led.close()
        response = JSONResponse({"schema_version": auth.AUTH_SCHEMA_VERSION, "ok": True})
        response.delete_cookie(auth.COOKIE_NAME, path="/")
        return response

    @app.post("/api/auth/password")
    async def auth_password(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        body = await _read_json(request)
        led = Ledger(settings.ledger_path)
        try:
            try:
                changed = auth.change_password(
                    led,
                    user["username"],
                    str(body.get("old_password") or ""),
                    str(body.get("new_password") or ""),
                )
            except ValueError as exc:
                return _error("validation_error", str(exc), 400)
            if not changed:
                return _error("invalid_credentials", "old password is incorrect", 400)
            token = auth.create_session(led, user["username"])
            led.audit(user["username"], "password_changed", f"user:{user['username']}", {})
        finally:
            led.close()
        response = JSONResponse({"schema_version": auth.AUTH_SCHEMA_VERSION, "ok": True})
        response.set_cookie(
            auth.COOKIE_NAME,
            token,
            httponly=True,
            samesite="lax",
            max_age=auth.SESSION_TTL_SECONDS,
            path="/",
        )
        return response

    # --- user & menu management (admin) ---------------------------------------

    @app.get("/api/v1/admin/users")
    def api_admin_users(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if user.get("role") != "admin":
            return _error("forbidden", "admin role required", 403)
        led = Ledger(settings.ledger_path)
        try:
            items = auth.list_users(led)
        finally:
            led.close()
        return _json({"schema_version": auth.AUTH_SCHEMA_VERSION, "items": items})

    @app.post("/api/v1/admin/users")
    async def api_admin_user_create(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if user.get("role") != "admin":
            return _error("forbidden", "admin role required", 403)
        body = await _read_json(request)
        led = Ledger(settings.ledger_path)
        try:
            try:
                created = auth.create_user(
                    led,
                    str(body.get("username") or ""),
                    str(body.get("password") or ""),
                    str(body.get("role") or "operator"),
                    str(body.get("display_name") or ""),
                )
            except ValueError as exc:
                return _error("validation_error", str(exc), 400)
            led.audit(user["username"], "user_created", f"user:{created['username']}", {"role": created["role"]})
        finally:
            led.close()
        return _json({"schema_version": auth.AUTH_SCHEMA_VERSION, "ok": True, "user": created})

    @app.put("/api/v1/admin/users/{user_id}")
    async def api_admin_user_update(user_id: int, request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if user.get("role") != "admin":
            return _error("forbidden", "admin role required", 403)
        body = await _read_json(request)
        led = Ledger(settings.ledger_path)
        try:
            try:
                updated = auth.update_user(
                    led,
                    user_id,
                    role=body.get("role"),
                    display_name=body.get("display_name"),
                    password=body.get("password"),
                )
            except ValueError as exc:
                return _error("validation_error", str(exc), 400)
            if updated is None:
                return _error("not_found", "user not found", 404)
            led.audit(user["username"], "user_updated", f"user:{updated['username']}", {"role": updated["role"]})
        finally:
            led.close()
        return _json({"schema_version": auth.AUTH_SCHEMA_VERSION, "ok": True, "user": updated})

    @app.delete("/api/v1/admin/users/{user_id}")
    def api_admin_user_delete(user_id: int, request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if user.get("role") != "admin":
            return _error("forbidden", "admin role required", 403)
        if int(user_id) == int(user.get("id") or 0):
            return _error("validation_error", "cannot delete the current user", 400)
        led = Ledger(settings.ledger_path)
        try:
            try:
                deleted = auth.delete_user(led, user_id)
            except ValueError as exc:
                return _error("validation_error", str(exc), 400)
            if not deleted:
                return _error("not_found", "user not found", 404)
            led.audit(user["username"], "user_deleted", f"user:{user_id}", {})
        finally:
            led.close()
        return _json({"schema_version": auth.AUTH_SCHEMA_VERSION, "ok": True})

    @app.get("/api/v1/admin/menus")
    def api_admin_menus(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if user.get("role") != "admin":
            return _error("forbidden", "admin role required", 403)
        led = Ledger(settings.ledger_path)
        try:
            items = auth.list_menus(led)
        finally:
            led.close()
        return _json({"schema_version": auth.AUTH_SCHEMA_VERSION, "items": items})

    @app.post("/api/v1/admin/menus")
    async def api_admin_menu_create(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if user.get("role") != "admin":
            return _error("forbidden", "admin role required", 403)
        body = await _read_json(request)
        led = Ledger(settings.ledger_path)
        try:
            try:
                created = auth.create_menu(
                    led,
                    key=str(body.get("key") or ""),
                    route=str(body.get("route") or ""),
                    label_zh=str(body.get("label_zh") or ""),
                    label_en=str(body.get("label_en") or ""),
                    sort_order=int(body.get("sort_order") or 0),
                    enabled=bool(body.get("enabled", True)),
                )
            except ValueError as exc:
                return _error("validation_error", str(exc), 400)
            led.audit(user["username"], "menu_created", f"menu:{created['key']}", {"route": created["route"]})
        finally:
            led.close()
        return _json({"schema_version": auth.AUTH_SCHEMA_VERSION, "ok": True, "menu": created})

    @app.put("/api/v1/admin/menus/{menu_id}")
    async def api_admin_menu_update(menu_id: int, request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if user.get("role") != "admin":
            return _error("forbidden", "admin role required", 403)
        body = await _read_json(request)
        fields = {key: body.get(key) for key in ("route", "label_zh", "label_en", "sort_order", "enabled") if key in body}
        led = Ledger(settings.ledger_path)
        try:
            updated = auth.update_menu(led, menu_id, **fields)
            if updated is None:
                return _error("not_found", "menu not found", 404)
            led.audit(user["username"], "menu_updated", f"menu:{updated['key']}", fields)
        finally:
            led.close()
        return _json({"schema_version": auth.AUTH_SCHEMA_VERSION, "ok": True, "menu": updated})

    @app.delete("/api/v1/admin/menus/{menu_id}")
    def api_admin_menu_delete(menu_id: int, request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if user.get("role") != "admin":
            return _error("forbidden", "admin role required", 403)
        led = Ledger(settings.ledger_path)
        try:
            deleted = auth.delete_menu(led, menu_id)
            if not deleted:
                return _error("not_found", "menu not found", 404)
            led.audit(user["username"], "menu_deleted", f"menu:{menu_id}", {})
        finally:
            led.close()
        return _json({"schema_version": auth.AUTH_SCHEMA_VERSION, "ok": True})

    # --- console write actions (authenticated) -------------------------------

    @app.get("/api/v1/chat")
    def api_chat_list(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        return _json(console_actions.get_chat(settings))

    @app.post("/api/v1/chat")
    async def api_chat_send(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if not _can_write(user):
            return _error("forbidden", "operator or admin role required", 403)
        body = await _read_json(request)
        try:
            result = console_actions.chat_with_steward(
                settings,
                str(body.get("content") or ""),
                username=user["username"],
                create_requirement=bool(body.get("create_requirement", False)),
            )
        except console_actions.ActionError as exc:
            return _error("validation_error", str(exc), 400)
        return _json(result)

    @app.post("/api/v1/feed")
    async def api_feed(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if not _can_write(user):
            return _error("forbidden", "operator or admin role required", 403)
        body = await _read_json(request)
        try:
            result = console_actions.feed_item(
                settings,
                text=str(body.get("text") or ""),
                url=str(body.get("url") or ""),
                title=str(body.get("title") or ""),
                username=user["username"],
                workspace_id=str(body.get("workspace") or ""),
            )
        except (console_actions.ActionError, ValueError) as exc:
            return _error("validation_error", str(exc), 400)
        return _json(result)

    @app.get("/api/v1/nova")
    async def api_nova_list(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        from . import nova as nova_mod

        led = Ledger(settings.ledger_path)
        try:
            enabled = runtime_settings.get_bool(led, "nova.enabled", False)
        finally:
            led.close()
        return _json({"enabled": enabled, "items": nova_mod.instances(settings)})

    @app.post("/api/v1/nova/seed")
    async def api_nova_seed(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if not _can_write(user):
            return _error("forbidden", "operator or admin role required", 403)
        body = await _read_json(request)
        from . import nova as nova_mod

        try:
            result = nova_mod.seed_project(
                settings,
                str(body.get("seed_text") or ""),
                username=user["username"],
                slug=str(body.get("slug") or ""),
            )
            if body.get("start_paused"):
                nova_mod.update_status(settings, result["profile_id"], "paused", user["username"], reason="created paused")
                result["status"] = "paused"
        except (nova_mod.NovaError, ValueError) as exc:
            return _error("validation_error", str(exc), 400)
        return _json(result)

    @app.post("/api/v1/nova/{profile_id}/graduate")
    async def api_nova_graduate(profile_id: str, request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if user.get("role") != "admin":
            return _error("forbidden", "admin role required for graduation", 403)
        from . import nova as nova_mod

        try:
            result = nova_mod.graduate(settings, profile_id, user["username"])
        except (nova_mod.NovaError, ValueError) as exc:
            return _error("validation_error", str(exc), 400)
        return _json(result)

    @app.post("/api/v1/nova/{profile_id}/stop")
    async def api_nova_stop(profile_id: str, request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if not _can_write(user):
            return _error("forbidden", "operator or admin role required", 403)
        from . import workspace as _ws

        try:
            _ws.get_profile(profile_id, settings.state_dir)
        except ValueError:
            return _error("not_found", f"unknown workspace {profile_id}", 404)
        led = Ledger(settings.ledger_path)
        try:
            led.set_meta(f"nova_stop.{profile_id}", "1")
            led.audit(user["username"], "nova_stop", f"workspace:{profile_id}", {})
        finally:
            led.close()
        return _json({"ok": True, "profile_id": profile_id, "stop": True})

    @app.post("/api/v1/nova/{profile_id}/resume")
    async def api_nova_resume(profile_id: str, request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if not _can_write(user):
            return _error("forbidden", "operator or admin role required", 403)
        from . import nova as nova_mod

        try:
            result = nova_mod.resume(settings, profile_id, user["username"])
        except (nova_mod.NovaError, ValueError) as exc:
            return _error("validation_error", str(exc), 400)
        return _json({"ok": True, "profile_id": profile_id, "status": result["status"]})

    @app.post("/api/v1/nova/{profile_id}/archive")
    async def api_nova_archive(profile_id: str, request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if user.get("role") != "admin":
            return _error("forbidden", "admin role required for archiving", 403)
        from . import nova as nova_mod

        try:
            result = nova_mod.update_status(settings, profile_id, "archived", user["username"], reason="console archive")
        except (nova_mod.NovaError, ValueError) as exc:
            return _error("validation_error", str(exc), 400)
        led = Ledger(settings.ledger_path)
        try:
            led.set_meta(f"nova_stop.{profile_id}", "1")
        finally:
            led.close()
        return _json({"ok": True, "profile_id": profile_id, "status": result["status"]})

    @app.get("/api/v1/workspaces")
    async def api_workspaces(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        from . import workshop as workshop_mod

        payload = workshop_mod.list_workspaces(settings)
        payload["budget"] = workshop_mod.budget(settings)
        return _json(payload)

    @app.get("/api/v1/workspaces/{ws_id}/detail")
    async def api_workspace_detail(ws_id: str, request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        from . import workshop as workshop_mod

        try:
            payload = workshop_mod.detail(settings, ws_id)
        except (workshop_mod.WorkshopError, ValueError) as exc:
            return _error("not_found", str(exc), 404)
        return _json(payload)

    @app.post("/api/v1/workspaces/{ws_id}/start")
    async def api_workspace_start(ws_id: str, request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if ws_id == "self":
            if user.get("role") != "admin":
                return _error("forbidden", "admin role required to start the host", 403)
        elif not _can_write(user):
            return _error("forbidden", "operator or admin role required", 403)
        from . import workshop as workshop_mod

        try:
            result = workshop_mod.start(settings, ws_id, username=user["username"])
        except (workshop_mod.WorkshopError, ValueError) as exc:
            return _error("validation_error", str(exc), 400)
        try:
            result["supervisor"] = workshop_mod.spawn_supervisor(settings, ws_id, username=user["username"])
        except Exception as exc:  # never fail the state flip because a spawn failed
            result["supervisor"] = {"spawned": False, "pid": None, "reason": f"spawn error: {exc}"}
        return _json(result)

    @app.post("/api/v1/workspaces/{ws_id}/pause")
    async def api_workspace_pause(ws_id: str, request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if ws_id == "self":
            if user.get("role") != "admin":
                return _error("forbidden", "admin role required to pause the host", 403)
        elif not _can_write(user):
            return _error("forbidden", "operator or admin role required", 403)
        from . import workshop as workshop_mod

        try:
            result = workshop_mod.pause(settings, ws_id, username=user["username"])
        except (workshop_mod.WorkshopError, ValueError) as exc:
            return _error("validation_error", str(exc), 400)
        return _json(result)

    @app.patch("/api/v1/workspaces/{ws_id}")
    async def api_workspace_update(ws_id: str, request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if not _can_write(user):
            return _error("forbidden", "operator or admin role required", 403)
        body = await _read_json(request)
        from . import workshop as workshop_mod

        try:
            result = workshop_mod.update(settings, ws_id, username=user["username"], fields=body)
        except (workshop_mod.WorkshopError, ValueError) as exc:
            return _error("validation_error", str(exc), 400)
        return _json(result)

    @app.delete("/api/v1/workspaces/{ws_id}")
    async def api_workspace_delete(ws_id: str, request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if user.get("role") != "admin":
            return _error("forbidden", "admin role required for deleting a workspace", 403)
        from . import workshop as workshop_mod

        try:
            result = workshop_mod.delete(settings, ws_id, username=user["username"])
        except (workshop_mod.WorkshopError, ValueError) as exc:
            return _error("validation_error", str(exc), 400)
        return _json(result)

    @app.post("/api/v1/seed")
    async def api_seed_save(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if not _can_write(user):
            return _error("forbidden", "operator or admin role required", 403)
        body = await _read_json(request)
        from . import workshop as workshop_mod

        wid = str(body.get("workspace") or "self")
        try:
            sc = workshop_mod.scoped_settings(settings, wid)
        except (workshop_mod.WorkshopError, ValueError) as exc:
            return _error("not_found", str(exc), 404)
        try:
            result = console_actions.save_seed(
                sc, str(body.get("content") or ""), username=user["username"], workspace_id=wid
            )
        except console_actions.ActionError as exc:
            return _error("validation_error", str(exc), 400)
        return _json(result)

    @app.post("/api/v1/control")
    async def api_control(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if user.get("role") != "admin":
            return _error("forbidden", "admin role required to control the host loop", 403)
        body = await _read_json(request)
        try:
            result = console_actions.control_loop(settings, str(body.get("action") or ""), username=user["username"])
        except console_actions.ActionError as exc:
            return _error("validation_error", str(exc), 400)
        return _json(result)

    @app.post("/api/v1/versions/rollback")
    async def api_versions_rollback(request: Request) -> Response:
        user = _user_from_request(settings, request)
        if user is None:
            return _error("unauthenticated", "login required", 401)
        if user.get("role") != "admin":
            return _error("forbidden", "admin role required to roll back the host", 403)
        body = await _read_json(request)
        try:
            result = console_actions.request_rollback(settings, str(body.get("version") or ""), username=user["username"])
        except console_actions.ActionError as exc:
            return _error("validation_error", str(exc), 400)
        return _json(result)

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str) -> Response:
        if full_path.startswith("api/"):
            return JSONResponse(
                {"error": {"code": "not_found", "message": f"unknown endpoint: /{full_path}"}}, status_code=404
            )
        if not index_file.is_file():
            return _console_missing()
        root = out_dir.resolve()
        for raw in (full_path, f"{full_path}.html", f"{full_path}/index.html"):
            candidate = (out_dir / raw).resolve()
            if candidate.is_file() and (candidate == root or root in candidate.parents):
                return FileResponse(str(candidate))
        return FileResponse(str(index_file))

    return app


def serve(settings: Settings | None = None, host: str = "127.0.0.1", port: int = 8899) -> None:
    import uvicorn

    uvicorn.run(create_app(settings or Settings.load()), host=host, port=port)
