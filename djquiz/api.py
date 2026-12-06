from ninja import NinjaAPI
from ninja.errors import ValidationError, HttpError

api = NinjaAPI(
    title="DJQuiz API",
    version="1.0.0",
    description="Backend API for the DJQuiz game engine — hosts launch sessions, players join.",
    docs_url="/docs",
)


@api.exception_handler(ValidationError)
def validation_error_handler(request, exc):
    return api.create_response(request, {"detail": exc.errors}, status=422)


# Routers are added in each app's api.py and imported here.
def register_routers():
    from accounts.api import router as accounts_router
    api.add_router("/auth/", accounts_router, tags=["Auth"])

    from questions.api import router as questions_router
    api.add_router("/questions/", questions_router)

    from games.api import router as games_router
    from games.api_content import router as games_content_router
    from games.api_internal import router as games_internal_router
    from games.api_media import router as games_media_router
    from ad_camp.api import router as ads_router, game_breaks_router as ads_game_router
    api.add_router("/games/", games_router, tags=["Games"])
    api.add_router("/games/", games_content_router)
    api.add_router("/internal/", games_internal_router, tags=["Internal"])
    api.add_router("/media/", games_media_router, tags=["Media"])
    api.add_router("/ads/", ads_router, tags=["Advertising"])
    api.add_router("/games/", ads_game_router, tags=["Advertising"])


register_routers()
