from fastapi import APIRouter

from app.api.v1.endpoints import (
    agents,
    audit,
    auth,
    awa,
    collaborations,
    conversations,
    delegations,
    departments,
    events,
    execution,
    governance,
    health,
    messages,
    missions,
    orchestrations,
    organization,
    runtime,
    skills,
    supervision,
    virtual_office,
    workflows,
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
api_v1_router.include_router(orchestrations.router)
api_v1_router.include_router(delegations.router)
api_v1_router.include_router(messages.router)
api_v1_router.include_router(collaborations.router)
api_v1_router.include_router(workflows.router)
api_v1_router.include_router(governance.router)
api_v1_router.include_router(supervision.router)
api_v1_router.include_router(execution.router)
api_v1_router.include_router(virtual_office.router)
