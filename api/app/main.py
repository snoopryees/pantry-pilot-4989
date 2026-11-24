from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers import hauls, me, pantry, plan, products, receipts, training
from app.services import receipt_reader

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Load the receipt model in the background now, so the first scan doesn't wait ~10 s for it.
    receipt_reader.warm_up()
    yield


# Tables are created and changed by Alembic migrations (`alembic upgrade head`), not at startup.
app = FastAPI(title="PantryPilot API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(receipts.router)
app.include_router(hauls.router)
app.include_router(products.router)
app.include_router(pantry.router)
app.include_router(plan.router)
app.include_router(me.router)
app.include_router(training.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
