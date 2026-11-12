"""HTTP routes for creating and listing persisted AI employees."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from database import get_db
from models import Employee
from schemas import EmployeeCreate, EmployeeListResponse, EmployeeRead

router = APIRouter(prefix="/api/employees", tags=["employees"])


@router.post(
    "", response_model=EmployeeRead, status_code=status.HTTP_201_CREATED
)
def create_employee(employee_data: EmployeeCreate, db: Session = Depends(get_db)):
    employee = Employee(**employee_data.model_dump())
    try:
        db.add(employee)
        db.commit()
        db.refresh(employee)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save employee.",
        ) from None

    return employee


@router.get("", response_model=EmployeeListResponse)
def list_employees(db: Session = Depends(get_db)):
    try:
        employees = db.scalars(
            select(Employee).order_by(
                Employee.created_at.desc(), Employee.id.desc()
            )
        ).all()
    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve employees.",
        ) from None

    return {"employees": employees}
