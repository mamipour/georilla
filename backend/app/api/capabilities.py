from fastapi import APIRouter

from backend.app.api.deps import CurrentUser
from backend.app.config import settings
from backend.app.schemas import CapabilitiesOut

router = APIRouter(tags=["capabilities"])


@router.get("/capabilities")
def capabilities(user: CurrentUser) -> CapabilitiesOut:
    """What the server has configured. The frontend gates the model picker,
    run button, and search-provider warnings on these flags."""
    return CapabilitiesOut(
        openai_configured=bool(settings.openai_api_key.strip()),
        search_configured=bool(settings.search_api_key.strip()),
        modes=list(settings.modes),
        models=list(settings.models),
        efforts=list(settings.efforts),
    )
