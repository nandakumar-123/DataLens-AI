from fastapi import APIRouter
from app.api.routes import agent1, agent2, agent3, agent4, agent6, agent7, agent8

router = APIRouter(
    prefix="/api/analysis",
    tags=["analysis"],
)

router.include_router(agent1.router)
router.include_router(agent2.router)
router.include_router(agent3.router)
router.include_router(agent4.router)
router.include_router(agent6.router)
router.include_router(agent7.router)
router.include_router(agent8.router)
