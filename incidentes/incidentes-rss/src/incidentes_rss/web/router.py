from fastapi import APIRouter

from .features.agente.rutas import router as agente
from .features.bandeja.rutas import router as bandeja
from .features.revision.rutas import router as revision

router = APIRouter()
for feature in (bandeja, revision, agente):
    router.include_router(feature)
