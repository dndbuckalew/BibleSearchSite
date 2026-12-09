"""Protected Stage startup for real account services and offline Scripture generation."""
import os

from fastapi import APIRouter, Depends, FastAPI

from fly_gateway import StageGateway


def create_app():
    if os.getenv("FLY_APP_NAME") != "bta-stage" or os.getenv("BTA_PUBLIC_WEB_ACCOUNTS") != "1":
        raise ValueError("This entrypoint requires the bta-stage web-account configuration.")
    token = os.environ["BTA_STAGE_SERVER_TOKEN"]
    os.environ["OPENAI_API_KEY"] = "offline-stage-fixture"

    from backend.account_local_runtime import mount_stage_web_gateway
    from backend.account_web_runtime import mount_configured_web_accounts
    from backend.api import query, results
    from stage_fixture import app as offline_fixture

    app = FastAPI(lifespan=offline_fixture.router.lifespan_context, telemetry={"logs": False})
    mount_configured_web_accounts(app)
    mount_stage_web_gateway(app)
    scripture_routes = [route for router in (query.router, results.router) for route in router.routes]
    require_session = Depends(app.state.require_reader_session)
    for route in scripture_routes:
        router = APIRouter()
        router.routes.append(route)
        app.include_router(router, dependencies=[require_session] if "POST" in route.methods else [])

    return StageGateway(app, token, enabled=True)
