"""Saved calculations are isolated by owner and require a verified account."""

from math import isfinite
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth.dependencies import get_verified_user
from app.database import get_db
from app.errors import error_responses
from app.models.calculation import Calculation
from app.models.user import User
from app.operations.factory import get_operation
from app.schemas.calculation import CalculationCreate, CalculationRead

router = APIRouter(responses=error_responses(403))


def validate_calculation(data: CalculationCreate, current_user: User):
    """Keep ownership fixed and reject results that cannot be returned as JSON."""
    if data.user_id != current_user.id:
        raise HTTPException(
            status_code=403, detail="user_id must match the authenticated user"
        )
    if not isfinite(get_operation(data.type)(data.a, data.b)):
        raise HTTPException(status_code=400, detail="Calculation result must be finite")


def get_owned_calculation(
    db: Session, calculation_id: UUID, user_id: UUID
) -> Calculation:
    calculation = (
        db.query(Calculation)
        .filter(
            Calculation.id == calculation_id,
            Calculation.user_id == user_id,
        )
        .first()
    )
    if calculation is None:
        raise HTTPException(status_code=404, detail="Calculation not found")
    return calculation


@router.post(
    "/calculations",
    response_model=CalculationRead,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(400, 401, 403),
    tags=["calculations"],
)
def create_calculation(
    data: CalculationCreate,
    current_user: User = Depends(get_verified_user),
    db: Session = Depends(get_db),
):
    validate_calculation(data, current_user)
    calculation = Calculation(
        a=data.a, b=data.b, type=data.type.value, user_id=current_user.id
    )
    try:
        db.add(calculation)
        db.commit()
        db.refresh(calculation)
        return calculation
    except SQLAlchemyError:
        db.rollback()
        raise


@router.get(
    "/calculations",
    response_model=list[CalculationRead],
    responses=error_responses(400, 401),
    tags=["calculations"],
)
def list_calculations(
    current_user: User = Depends(get_verified_user),
    db: Session = Depends(get_db),
):
    return db.query(Calculation).filter(Calculation.user_id == current_user.id).all()


@router.get(
    "/calculations/{id}",
    response_model=CalculationRead,
    responses=error_responses(400, 401, 404),
    tags=["calculations"],
)
def read_calculation(
    id: UUID,
    current_user: User = Depends(get_verified_user),
    db: Session = Depends(get_db),
):
    return get_owned_calculation(db, id, current_user.id)


@router.put(
    "/calculations/{id}",
    response_model=CalculationRead,
    responses=error_responses(400, 401, 403, 404),
    tags=["calculations"],
)
def update_calculation(
    id: UUID,
    data: CalculationCreate,
    current_user: User = Depends(get_verified_user),
    db: Session = Depends(get_db),
):
    calculation = get_owned_calculation(db, id, current_user.id)
    validate_calculation(data, current_user)
    try:
        calculation.a = data.a
        calculation.b = data.b
        calculation.type = data.type.value
        db.commit()
        db.refresh(calculation)
        return calculation
    except SQLAlchemyError:
        db.rollback()
        raise


@router.delete(
    "/calculations/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(400, 401, 404),
    tags=["calculations"],
)
def delete_calculation(
    id: UUID,
    current_user: User = Depends(get_verified_user),
    db: Session = Depends(get_db),
):
    calculation = get_owned_calculation(db, id, current_user.id)
    try:
        db.delete(calculation)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    return Response(status_code=status.HTTP_204_NO_CONTENT)
