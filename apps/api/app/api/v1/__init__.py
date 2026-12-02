"""v1 路由汇总。新增模块时只需在这里注册一个子路由。"""

from fastapi import APIRouter, Depends

from . import auth, classroom, courses, health, learning, materials, meta, models, teaching, vision

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
_protected = [Depends(auth.require_current_user), Depends(auth.require_csrf)]
api_router.include_router(meta.router, dependencies=_protected)
api_router.include_router(materials.router, dependencies=_protected)
api_router.include_router(models.router, dependencies=_protected)
api_router.include_router(courses.router, dependencies=_protected)
api_router.include_router(courses.node_router, dependencies=_protected)
api_router.include_router(classroom.router, dependencies=_protected)
api_router.include_router(teaching.router, dependencies=_protected)
api_router.include_router(learning.router, dependencies=_protected)

api_router.include_router(vision.router, dependencies=_protected)
