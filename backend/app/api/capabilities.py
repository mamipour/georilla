from fastapi import APIRouter

from backend.app.adapters import engine, search
from backend.app.api.deps import CurrentUser
from backend.app.config import settings
from backend.app.schemas import CapabilitiesOut

router = APIRouter(tags=["capabilities"])


@router.get("/capabilities")
def capabilities(user: CurrentUser) -> CapabilitiesOut:
    """What the server has configured. The frontend gates the model picker,
    run button, and search-provider warnings on these flags."""
    return CapabilitiesOut(
        openai_configured=engine.configured(),
        search_configured=search.configured(),
        modes=list(settings.modes),
        models=list(settings.models),
        efforts=list(settings.efforts),
    )
