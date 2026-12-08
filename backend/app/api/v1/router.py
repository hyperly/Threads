from fastapi import APIRouter, Depends

from app.api.v1 import analytics, auth, brands, cases, generations, memory_engage, publish, review, test_api, users
from app.core.security import require_auth

api_router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_auth)])
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(cases.router)
api_router.include_router(brands.router)
api_router.include_router(generations.router)
api_router.include_router(review.router)
api_router.include_router(publish.router)
api_router.include_router(analytics.router)
api_router.include_router(test_api.router)
api_router.include_router(memory_engage.router)
