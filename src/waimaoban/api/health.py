"""健康检查。"""

from fastapi import APIRouter

from waimaoban import __version__

router = APIRouter()


@router.get("/health", summary="健康检查")
async def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}
