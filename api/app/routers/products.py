from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session, sessionmaker

from app.auth import UserDep
from app.db import get_session_factory
from app.models import ProductLookup
from app.services.products import look_up_product, scanned_barcode

router = APIRouter(prefix="/products", tags=["products"])

FactoryDep = Annotated[sessionmaker[Session], Depends(get_session_factory)]
NOT_A_BARCODE = "That isn't a product barcode. Scan the barcode again or type the name."


@router.get("/{code}", response_model=ProductLookup)
async def get_product(
    _user_id: UserDep,
    factory: FactoryDep,
    code: Annotated[str, Path(max_length=20)],
) -> ProductLookup:
    """A barcode scanned in the app -> its product, package size, storage and best-before
    estimates. An unknown product is still a 200 with found=False, so the user can type it."""
    barcode = scanned_barcode(code)
    if barcode is None:
        raise HTTPException(status_code=422, detail=NOT_A_BARCODE)
    return await look_up_product(barcode, date.today(), factory)
