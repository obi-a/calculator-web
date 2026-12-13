"""Public arithmetic endpoints, independent of account storage."""

from math import isfinite

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.errors import error_responses
from app.operations.factory import get_operation

router = APIRouter(tags=["arithmetic"], responses=error_responses(400))


class OperationRequest(BaseModel):
    a: float = Field(allow_inf_nan=False)
    b: float = Field(allow_inf_nan=False)


class OperationResponse(BaseModel):
    result: float


def calculate(data: OperationRequest, operation: str) -> OperationResponse:
    try:
        result = get_operation(operation)(data.a, data.b)
        if not isfinite(result):
            raise ValueError("Calculation result must be finite")
        return OperationResponse(result=result)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/add", response_model=OperationResponse)
def add(data: OperationRequest):
    return calculate(data, "add")


@router.post("/subtract", response_model=OperationResponse)
def subtract(data: OperationRequest):
    return calculate(data, "subtract")


@router.post("/multiply", response_model=OperationResponse)
def multiply(data: OperationRequest):
    return calculate(data, "multiply")


@router.post("/divide", response_model=OperationResponse)
def divide(data: OperationRequest):
    return calculate(data, "divide")
