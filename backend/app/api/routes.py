"""Composition root for API route modules."""

from fastapi import APIRouter

from app.api.endpoints.admin import router as admin_router
try:
    from app.api.endpoints.admin_crawler import router as admin_crawler_router
except ImportError:
    admin_crawler_router = None  # crawler 模块未安装时降级
from app.api.endpoints.admin_users import router as admin_users_router
from app.api.endpoints.analytics import router as analytics_router
from app.api.endpoints.auth import router as auth_router
from app.api.endpoints.chat import router as chat_router
from app.api.endpoints.collect import router as collect_router
from app.api.endpoints.follow import router as follow_router
from app.api.endpoints.knowledge import router as knowledge_router
from app.api.endpoints.leaderboard import router as leaderboard_router
from app.api.endpoints.notifications import router as notifications_router
from app.api.endpoints.posts import router as posts_router
from app.api.endpoints.recommendations import router as recommendations_router
from app.api.endpoints.share import router as share_router
from app.api.endpoints.system import router as system_router
from app.api.endpoints.users import router as users_router
from app.api.endpoints.view import router as view_router
from app.api.endpoints.voice import router as voice_router

router = APIRouter()

router.include_router(auth_router)
router.include_router(users_router)
router.include_router(follow_router)
router.include_router(collect_router)
router.include_router(view_router)
router.include_router(share_router)
router.include_router(admin_router)
if admin_crawler_router is not None:
    router.include_router(admin_crawler_router)
router.include_router(admin_users_router)
router.include_router(system_router)
router.include_router(knowledge_router)
router.include_router(chat_router)
router.include_router(voice_router)
router.include_router(analytics_router)
router.include_router(notifications_router)
router.include_router(recommendations_router)
router.include_router(leaderboard_router)
router.include_router(posts_router)
