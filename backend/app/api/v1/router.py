"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1.endpoints import analysis, analytics, audit, auth, conversations, findings, jobs, policies, reviews

api_v1_router = APIRouter()
api_v1_router.include_router(auth.router)
api_v1_router.include_router(conversations.router)
api_v1_router.include_router(policies.router)
api_v1_router.include_router(findings.router)
api_v1_router.include_router(analysis.router)
api_v1_router.include_router(reviews.router)
api_v1_router.include_router(audit.router)
api_v1_router.include_router(jobs.router)
api_v1_router.include_router(analytics.router)
