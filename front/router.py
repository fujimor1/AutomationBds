from fastapi import APIRouter

from .features.agente.rutas import router as agente
from .features.bandeja.rutas import router as bandeja
from .features.casos.rutas import router as casos
from .features.revision.rutas import router as revision

router = APIRouter()
# casos va al final: su ruta /{modulo} aceptaría también /historial.
for feature in (bandeja, revision, agente, casos):
    router.include_router(feature)
