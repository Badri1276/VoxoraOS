"""Persistent, employee-scoped Knowledge Base APIs."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from database import get_db
from document_extraction import (
    MAX_UPLOAD_BYTES,
    extract_document_text,
)
from knowledge_service import MAX_SOURCE_CHARACTERS, chunk_text
from models import Employee, KnowledgeChunk, KnowledgeSource, utc_now
from tenant_security import tenant_id_for_request

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])
logger = logging.getLogger(__name__)
MAX_EMPLOYEE_KNOWLEDGE_CHUNKS = 2_000


class KnowledgeSourceWrite(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str = Field(min_length=1, max_length=160)
    source_type: Literal["manual", "faq"] = "manual"
    content: str = Field(min_length=1, max_length=MAX_SOURCE_CHARACTERS)
    question: str | None = Field(default=None, max_length=1000)
    employee_ids: list[int] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_question(self):
        if self.source_type == "faq" and not (self.question or "").strip():
            raise ValueError("A question is required for an FAQ.")
        if self.source_type == "manual" and self.question is not None:
            raise ValueError("Questions are only used for FAQ sources.")
        return self


class KnowledgeSourceUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=160)
    content: str | None = Field(default=None, min_length=1, max_length=MAX_SOURCE_CHARACTERS)
    question: str | None = Field(default=None, max_length=1000)
    employee_ids: list[int] | None = Field(default=None, min_length=1, max_length=100)


def _employees_for_ids(db: Session, employee_ids: list[int], tenant_id: str) -> list[Employee]:
    if len(set(employee_ids)) != len(employee_ids) or any(value <= 0 for value in employee_ids):
        raise HTTPException(status_code=422, detail="Choose valid employees without duplicates.")
    employees = list(db.scalars(select(Employee).where(
        Employee.id.in_(employee_ids), Employee.is_active.is_(True), Employee.tenant_id == tenant_id
    )).all())
    if len(employees) != len(employee_ids):
        raise HTTPException(status_code=422, detail="One or more selected employees do not exist.")
    return employees


def _summary(source: KnowledgeSource, tenant_id: str, *, include_content: bool = False) -> dict:
    tenant_employees = [employee for employee in source.employees if employee.tenant_id == tenant_id]
    result = {
        "id": source.id,
        "title": source.title,
        "source_type": source.source_type,
        "file_name": source.file_name,
        "question": source.question,
        "content_preview": source.content[:280],
        "character_count": len(source.content),
        "employee_ids": [employee.id for employee in tenant_employees],
        "employee_names": [employee.name for employee in tenant_employees],
        "created_at": source.created_at,
        "updated_at": source.updated_at,
    }
    if include_content:
        result["content"] = source.content
    return result


def _replace_chunks(source: KnowledgeSource, content: str) -> None:
    source.chunks.clear()
    source.chunks.extend(
        KnowledgeChunk(position=position, content=value)
        for position, value in enumerate(chunk_text(content))
    )


def _ensure_employee_capacity(
    db: Session,
    employees: list[Employee],
    added_chunks: int,
    *,
    excluding_source_id: int | None = None,
) -> None:
    for employee in employees:
        statement = (
            select(func.count(KnowledgeChunk.id))
            .join(KnowledgeSource, KnowledgeChunk.source_id == KnowledgeSource.id)
            .where(KnowledgeSource.employees.any(Employee.id == employee.id))
        )
        if excluding_source_id is not None:
            statement = statement.where(KnowledgeSource.id != excluding_source_id)
        current_chunks = db.scalar(statement) or 0
        if current_chunks + added_chunks > MAX_EMPLOYEE_KNOWLEDGE_CHUNKS:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"{employee.name} has reached the knowledge limit of "
                    f"{MAX_EMPLOYEE_KNOWLEDGE_CHUNKS} searchable sections."
                ),
            )


def _commit_or_raise(db: Session, message: str) -> None:
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail=message) from None


@router.get("")
def list_knowledge_sources(
    employee_id: int | None = None,
    source_type: Literal["manual", "faq", "document"] | None = None,
    tenant_id: str = Depends(tenant_id_for_request),
    db: Session = Depends(get_db),
):
    statement = select(KnowledgeSource).options(selectinload(KnowledgeSource.employees)).where(
        KnowledgeSource.employees.any(Employee.tenant_id == tenant_id),
        ~KnowledgeSource.employees.any(Employee.tenant_id != tenant_id),
    )
    if employee_id is not None:
        statement = statement.where(
            KnowledgeSource.employees.any(
                (Employee.id == employee_id) & (Employee.tenant_id == tenant_id)
            )
        )
    if source_type is not None:
        statement = statement.where(KnowledgeSource.source_type == source_type)
    sources = db.scalars(statement.order_by(KnowledgeSource.updated_at.desc())).all()
    return {"sources": [_summary(source, tenant_id) for source in sources]}


@router.get("/{source_id}")
def get_knowledge_source(
    source_id: int,
    tenant_id: str = Depends(tenant_id_for_request),
    db: Session = Depends(get_db),
):
    source = db.scalar(
        select(KnowledgeSource)
        .options(selectinload(KnowledgeSource.employees))
        .where(
            KnowledgeSource.id == source_id,
            KnowledgeSource.employees.any(Employee.tenant_id == tenant_id),
            ~KnowledgeSource.employees.any(Employee.tenant_id != tenant_id),
        )
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Knowledge source not found.")
    return _summary(source, tenant_id, include_content=True)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_knowledge_source(
    source_data: KnowledgeSourceWrite,
    tenant_id: str = Depends(tenant_id_for_request),
    db: Session = Depends(get_db),
):
    employees = _employees_for_ids(db, source_data.employee_ids, tenant_id)
    chunks = chunk_text(source_data.content)
    _ensure_employee_capacity(db, employees, len(chunks))
    source = KnowledgeSource(
        title=source_data.title,
        source_type=source_data.source_type,
        question=source_data.question if source_data.source_type == "faq" else None,
        content=source_data.content,
        employees=employees,
    )
    source.chunks.extend(
        KnowledgeChunk(position=position, content=value)
        for position, value in enumerate(chunks)
    )
    db.add(source)
    _commit_or_raise(db, "Unable to save knowledge source.")
    db.refresh(source)
    return _summary(source, tenant_id, include_content=True)


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_knowledge_document(
    file: UploadFile = File(...),
    employee_ids: str = Form(...),
    title: str | None = Form(default=None),
    tenant_id: str = Depends(tenant_id_for_request),
    db: Session = Depends(get_db),
):
    filename = Path(file.filename or "").name
    if not filename or len(filename) > 255:
        raise HTTPException(status_code=422, detail="Choose a document with a valid filename.")
    if file.size is not None and file.size > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="The maximum upload size is 10 MB.")
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="The maximum upload size is 10 MB.")
    try:
        ids = json.loads(employee_ids)
        if not isinstance(ids, list) or not ids or not all(isinstance(value, int) for value in ids):
            raise ValueError
    except (json.JSONDecodeError, TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Select at least one employee.") from None
    try:
        content = extract_document_text(filename, data).strip()
        chunks = chunk_text(content)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if not content or not chunks:
        raise HTTPException(status_code=422, detail="No readable text was found in the document.")

    employees = _employees_for_ids(db, ids, tenant_id)
    _ensure_employee_capacity(db, employees, len(chunks))
    source = KnowledgeSource(
        title=(title or "").strip()[:160] or Path(filename).stem[:160],
        source_type="document",
        file_name=filename,
        content=content,
        employees=employees,
        chunks=[
            KnowledgeChunk(position=position, content=value)
            for position, value in enumerate(chunks)
        ],
    )
    db.add(source)
    _commit_or_raise(db, "Unable to save the uploaded document.")
    db.refresh(source)
    logger.info(
        "knowledge_document_saved bytes=%d characters=%d chunks=%d",
        len(data), len(content), len(chunks),
    )
    return _summary(source, tenant_id, include_content=True)


@router.patch("/{source_id}")
def update_knowledge_source(
    source_id: int,
    changes: KnowledgeSourceUpdate,
    tenant_id: str = Depends(tenant_id_for_request),
    db: Session = Depends(get_db),
):
    source = db.scalar(
        select(KnowledgeSource)
        .options(selectinload(KnowledgeSource.employees))
        .where(
            KnowledgeSource.id == source_id,
            KnowledgeSource.employees.any(Employee.tenant_id == tenant_id),
            ~KnowledgeSource.employees.any(Employee.tenant_id != tenant_id),
        )
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Knowledge source not found.")
    values = changes.model_dump(exclude_unset=True)
    if not values:
        raise HTTPException(status_code=400, detail="Provide at least one field to update.")
    if source.source_type != "faq" and "question" in values:
        raise HTTPException(status_code=400, detail="Only FAQ sources have a question.")
    if source.source_type == "faq" and values.get("question", source.question) is None:
        raise HTTPException(status_code=422, detail="FAQ question cannot be empty.")

    new_employees = None
    if "employee_ids" in values:
        new_employees = _employees_for_ids(db, values.pop("employee_ids"), tenant_id)
    content_changed = "content" in values and values["content"] != source.content
    for field, value in values.items():
        setattr(source, field, value)
    if new_employees is not None:
        source.employees = new_employees
    if content_changed:
        _replace_chunks(source, source.content)
    if new_employees is not None or content_changed:
        chunk_count = len(chunk_text(source.content))
        _ensure_employee_capacity(
            db,
            new_employees if new_employees is not None else source.employees,
            chunk_count,
            excluding_source_id=source.id,
        )
    source.updated_at = utc_now()
    _commit_or_raise(db, "Unable to update knowledge source.")
    db.refresh(source)
    return _summary(source, tenant_id, include_content=True)


@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_knowledge_source(
    source_id: int,
    tenant_id: str = Depends(tenant_id_for_request),
    db: Session = Depends(get_db),
):
    source = db.scalar(
        select(KnowledgeSource)
        .options(selectinload(KnowledgeSource.employees))
        .where(
            KnowledgeSource.id == source_id,
            KnowledgeSource.employees.any(Employee.tenant_id == tenant_id),
            ~KnowledgeSource.employees.any(Employee.tenant_id != tenant_id),
        )
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Knowledge source not found.")
    source.employees.clear()
    source.chunks.clear()
    db.delete(source)
    _commit_or_raise(db, "Unable to delete knowledge source.")
    return None
