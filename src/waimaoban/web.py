"""托管 dashboard 构建产物。没有 dist 时只提供 API。"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

logger = logging.getLogger("waimaoban")


def find_dashboard_dist() -> Path | None:
    """优先使用 WAIMAOBAN_DASHBOARD_DIST，否则查找当前目录和源码树中的 dashboard/dist。"""
    raw = os.environ.get("WAIMAOBAN_DASHBOARD_DIST", "").strip()
    if raw:
        path = Path(raw).expanduser()
        if (path / "index.html").is_file():
            return path
        logger.warning("控制台目录无效：%s", path)
        return None
    candidates = (
        Path.cwd() / "dashboard" / "dist",
        Path(__file__).resolve().parents[2] / "dashboard" / "dist",
    )
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    return None


class SpaStaticFiles(StaticFiles):
    """静态文件。没有对应文件的前端路由回退到 index.html。"""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code == 404 and _use_index(path):
                return await super().get_response("index.html", scope)
            if exc.status_code == 404:
                return Response(
                    status_code=404,
                    content="未找到文件",
                    media_type="text/plain; charset=utf-8",
                )
            raise


def mount_dashboard(app: FastAPI) -> Path | None:
    directory = find_dashboard_dist()
    if directory is None:
        return None
    app.mount(
        "/",
        SpaStaticFiles(directory=str(directory), html=True),
        name="dashboard",
    )
    logger.info("已托管控制台：%s", directory)
    return directory


def _use_index(path: str) -> bool:
    name = os.path.basename(path)
    if name in {"", "."}:
        return True
    return "." not in name
