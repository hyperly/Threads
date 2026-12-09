from fastapi import APIRouter, Depends

from app.api.v1 import analytics, assets, audit, auth, autopilot, billing, brands, cases, generation_jobs, generations, llm_gateway, memory_engage, oauth, publish, review, test_api, users, workspaces
from app.core.security import require_auth

api_router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_auth)])
api_router.include_router(auth.router)
api_router.include_router(assets.router)
api_router.include_router(workspaces.router)
api_router.include_router(users.router)
api_router.include_router(audit.router)
api_router.include_router(billing.router)
api_router.include_router(llm_gateway.router)
api_router.include_router(oauth.router)
api_router.include_router(cases.router)
api_router.include_router(brands.router)
api_router.include_router(generations.router)
api_router.include_router(generation_jobs.router)
api_router.include_router(review.router)
api_router.include_router(autopilot.router)
api_router.include_router(publish.router)
api_router.include_router(analytics.router)
api_router.include_router(test_api.router)
api_router.include_router(memory_engage.router)
