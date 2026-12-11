"""Knowledge base endpoints (tenant-scoped)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.tenant import BusinessContext, get_business_context
from app.schemas.knowledge import KnowledgeCreate, KnowledgeRead, KnowledgeUpdate
from app.services import knowledge_service

router = APIRouter()


@router.get("", response_model=list[KnowledgeRead])
def list_documents(
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[KnowledgeRead]:
    documents = knowledge_service.list_documents(db, context.business_id)
    return [KnowledgeRead.model_validate(doc) for doc in documents]


@router.post("", response_model=KnowledgeRead, status_code=status.HTTP_201_CREATED)
def create_document(
    data: KnowledgeCreate,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> KnowledgeRead:
    document = knowledge_service.create_document(db, context.business, context.user, data)
    return KnowledgeRead.model_validate(document)


@router.patch("/{document_id}", response_model=KnowledgeRead)
def update_document(
    document_id: uuid.UUID,
    data: KnowledgeUpdate,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> KnowledgeRead:
    document = knowledge_service.update_document(
        db, context.business, context.user, document_id, data
    )
    return KnowledgeRead.model_validate(document)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: uuid.UUID,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
):
    knowledge_service.delete_document(db, context.business, context.user, document_id)
