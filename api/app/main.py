from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers import hauls, me, pantry, plan, receipts

settings = get_settings()

# Tables are created and changed by Alembic migrations (`alembic upgrade head`), not at startup.
app = FastAPI(title="PantryPilot API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(receipts.router)
app.include_router(hauls.router)
app.include_router(pantry.router)
app.include_router(plan.router)
app.include_router(me.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
