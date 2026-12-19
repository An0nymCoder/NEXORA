from fastapi import APIRouter

from app.api.v1.endpoints import (
    agents,
    audit,
    auth,
    awa,
    conversations,
    departments,
    events,
    health,
    missions,
    organization,
    runtime,
    skills,
)

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(organization.router)
api_v1_router.include_router(departments.router)
api_v1_router.include_router(agents.router)
api_v1_router.include_router(audit.router)
api_v1_router.include_router(events.router)
api_v1_router.include_router(conversations.router)
api_v1_router.include_router(awa.router)
api_v1_router.include_router(missions.router)
api_v1_router.include_router(runtime.router)
api_v1_router.include_router(skills.router)
