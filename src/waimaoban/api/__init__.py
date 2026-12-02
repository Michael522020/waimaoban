"""HTTP API 公开接口。"""

from waimaoban.api.approvals import router as approvals_router
from waimaoban.api.audit import router as audit_router
from waimaoban.api.auth import router as auth_router
from waimaoban.api.channels import router as channels_router
from waimaoban.api.cron import router as cron_router
from waimaoban.api.experts import router as experts_router
from waimaoban.api.health import router as health_router
from waimaoban.api.inquiries import router as inquiries_router
from waimaoban.api.kb import router as kb_router
from waimaoban.api.kuajing import router as kuajing_router
from waimaoban.api.kuajing_flow import router as kuajing_flow_router
from waimaoban.api.mcp import router as mcp_router
from waimaoban.api.models import router as models_router
from waimaoban.api.profiles import router as profiles_router
from waimaoban.api.sessions import router as sessions_router
from waimaoban.api.skills import router as skills_router
from waimaoban.api.trade import router as trade_router
from waimaoban.api.trade_flow import router as trade_flow_router
from waimaoban.api.users import router as users_router

__all__ = [
    "approvals_router",
    "audit_router",
    "auth_router",
    "channels_router",
    "cron_router",
    "experts_router",
    "health_router",
    "inquiries_router",
    "kb_router",
    "kuajing_flow_router",
    "kuajing_router",
    "mcp_router",
    "models_router",
    "profiles_router",
    "sessions_router",
    "skills_router",
    "trade_flow_router",
    "trade_router",
    "users_router",
]
