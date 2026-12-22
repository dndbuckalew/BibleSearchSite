# backend/main.py

from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

# ------------------------------------------------------------------
# Routers (import only — do NOT include yet)
# ------------------------------------------------------------------

# Phase 9: WHY gate
from backend.api.query import router as query_router

# Phase 9.5: WHAT execution
from backend.api.results import router as results_router

# Other feature routers
from backend.routes.persona_routes import router as persona_router
from backend.routes.flipped_routes import router as flipped_router
from backend.routes.audience.audience_routes import router as audience_router

# ------------------------------------------------------------------
# API OPENAI
# ------------------------------------------------------------------

from dotenv import load_dotenv
load_dotenv()

import os

print("===================================")
print("OPENAI KEY LOADED:", os.getenv("OPENAI_API_KEY") is not None)

print("===================================")

# ------------------------------------------------------------------
# App initialization
# ------------------------------------------------------------------

app = FastAPI(
    title="Bible Therapy Assistant™",
    description="Production API for the Bible Therapy Assistant™",
    version="2.0.0",
)

# ------------------------------------------------------------------
# CORS (relaxed for development; tighten for production later)
# ------------------------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],        # allow all origins
    allow_credentials=False,    # 🔴 CHANGE THIS
    allow_methods=["*"],
    allow_headers=["*"],
)

# ------------------------------------------------------------------
# Routers (order matters conceptually, not technically)
# ------------------------------------------------------------------

if os.getenv("BTA_LOCAL_ACCOUNT_TESTS") == "1":
    from backend.account_local_runtime import mount_local_account_fixture

    mount_local_account_fixture(app)
elif os.getenv("BTA_STAGE_ACCOUNT_PREVIEW") == "1":
    from backend.account_local_runtime import mount_stage_account_fixture

    mount_stage_account_fixture(app)

elif os.getenv("BTA_PUBLIC_WEB_ACCOUNTS") == "1":
    from backend.account_web_runtime import mount_configured_web_accounts

    mount_configured_web_accounts(app)
    if os.getenv("FLY_APP_NAME") == "bta-stage":
        from backend.account_local_runtime import mount_stage_web_gateway

        mount_stage_web_gateway(app)

reader_dependencies = []
default_reader_gate = "0" if os.getenv("FLY_APP_NAME") == "biblesearchsite" else os.getenv("BTA_PUBLIC_WEB_ACCOUNTS", "0")
if os.getenv("BTA_REQUIRE_READER_SESSION", default_reader_gate) == "1":
    dependency = getattr(app.state, "require_reader_session", None)
    if dependency is None:
        raise RuntimeError("Scripture session enforcement requires an account runtime.")
    reader_dependencies = [Depends(dependency)]

# WHY page — intent, guardrails, redirect logic
from backend.study_mount import mount as mount_study
if not mount_study(app):
    for route in query_router.routes:
        dependencies = reader_dependencies if "POST" in route.methods else []
        single_route = APIRouter()
        single_route.routes.append(route)
        app.include_router(single_route, tags=["Query"], dependencies=dependencies)

    # WHAT page — deterministic execution only
    app.include_router(results_router, tags=["Results"], dependencies=reader_dependencies)

# Persona selection
app.include_router(
    persona_router,
    prefix="/api/persona",
    tags=["Persona"],
)

# Flipped / reflective interaction routes
app.include_router(
    flipped_router,
    prefix="/api/flipped",
    tags=["Flipped Interaction"],
    dependencies=reader_dependencies,
)

app.include_router(audience_router)

# ------------------------------------------------------------------
# Health check
# ------------------------------------------------------------------

@app.get("/health", tags=["default"])
def health_check():
    return {"status": "ok"}

@app.get("/")
def root():
    return {"message": "BibleSearchSite API is running"}
    
