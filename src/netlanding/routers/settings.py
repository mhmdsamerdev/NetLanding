from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from ..database import get_db
from .. import models, schemas

router = APIRouter(prefix="/api/settings", tags=["settings"])


def get_or_create_settings(db: Session) -> models.Settings:
    settings = db.query(models.Settings).first()
    if not settings:
        settings = models.Settings(base_currency="USD")
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings


@router.get("", response_model=schemas.SettingsOut)
def get_settings(db: Session = Depends(get_db)):
    return get_or_create_settings(db)


@router.put("", response_model=schemas.SettingsOut)
def update_settings(payload: schemas.SettingsUpdate, db: Session = Depends(get_db)):
    settings = get_or_create_settings(db)
    if payload.base_currency != settings.base_currency:
        # Saved rates are relative to the current base; changing it would corrupt that history.
        used = db.query(models.Entry).filter(
            models.Entry.gross_currency != settings.base_currency, models.Entry.fx_rate.isnot(None)
        ).count()
        if used:
            raise HTTPException(status_code=409, detail="Home currency can't change while entries have exchange rates saved.")
        # Rates on base-currency entries are ignored; clear them so they can't turn live under the new base.
        db.query(models.Entry).update({models.Entry.fx_rate: None})
    settings.base_currency = payload.base_currency
    db.commit()
    db.refresh(settings)
    return settings
