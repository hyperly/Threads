from fastapi import APIRouter

from app.api.v1 import analytics, brands, cases, generations, memory_engage, publish, review, test_api

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(cases.router)
api_router.include_router(brands.router)
api_router.include_router(generations.router)
api_router.include_router(review.router)
api_router.include_router(publish.router)
api_router.include_router(analytics.router)
api_router.include_router(test_api.router)
api_router.include_router(memory_engage.router)
