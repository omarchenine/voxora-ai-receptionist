"""Knowledge base storage and local search.

Search uses PostgreSQL full text search (``websearch_to_tsquery``) with a simple
``ILIKE`` fallback. No embedding service and no external API is involved.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.account import Business, User
from app.models.enums import KnowledgeCategory
from app.models.knowledge import KnowledgeDocument
from app.schemas.knowledge import KnowledgeCreate, KnowledgeUpdate
from app.services.audit_service import record_audit

_TOKEN_SPLIT = (" ", ",", ".", "?", "!", "\n", "\t", ";", ":", "'", '"')


def _not_found() -> Exception:
    from fastapi import HTTPException, status

    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge document not found")


def list_documents(
    db: Session, business_id: uuid.UUID, *, active_only: bool = False
) -> list[KnowledgeDocument]:
    stmt = select(KnowledgeDocument).where(KnowledgeDocument.business_id == business_id)
    if active_only:
        stmt = stmt.where(KnowledgeDocument.active.is_(True))
    return list(db.execute(stmt.order_by(KnowledgeDocument.title)).scalars())


def get_document(
    db: Session, business_id: uuid.UUID, document_id: uuid.UUID
) -> KnowledgeDocument:
    document = db.execute(
        select(KnowledgeDocument).where(
            KnowledgeDocument.id == document_id,
            KnowledgeDocument.business_id == business_id,
        )
    ).scalar_one_or_none()
    if document is None:
        raise _not_found()
    return document


def create_document(
    db: Session, business: Business, actor: User | None, data: KnowledgeCreate
) -> KnowledgeDocument:
    document = KnowledgeDocument(
        business_id=business.id,
        title=data.title.strip(),
        content=data.content.strip(),
        category=data.category,
        active=data.active,
    )
    db.add(document)
    db.flush()
    record_audit(
        db,
        action="knowledge.created",
        business_id=business.id,
        actor_user_id=actor.id if actor else None,
        entity_type="knowledge_document",
        entity_id=document.id,
        details={"title": document.title},
    )
    db.commit()
    db.refresh(document)
    return document


def update_document(
    db: Session, business: Business, actor: User | None, document_id: uuid.UUID, data: KnowledgeUpdate
) -> KnowledgeDocument:
    document = get_document(db, business.id, document_id)
    payload = data.model_dump(exclude_unset=True)
    for field, value in payload.items():
        setattr(document, field, value)
    record_audit(
        db,
        action="knowledge.updated",
        business_id=business.id,
        actor_user_id=actor.id if actor else None,
        entity_type="knowledge_document",
        entity_id=document.id,
        details={"fields": sorted(payload.keys())},
    )
    db.commit()
    db.refresh(document)
    return document


def delete_document(
    db: Session, business: Business, actor: User | None, document_id: uuid.UUID
) -> None:
    document = get_document(db, business.id, document_id)
    db.delete(document)
    record_audit(
        db,
        action="knowledge.deleted",
        business_id=business.id,
        actor_user_id=actor.id if actor else None,
        entity_type="knowledge_document",
        entity_id=document_id,
    )
    db.commit()


def _tokens(query: str) -> list[str]:
    raw = query.lower()
    for sep in _TOKEN_SPLIT:
        raw = raw.replace(sep, " ")
    return [token for token in raw.split() if len(token) > 1]


def search(
    db: Session, business_id: uuid.UUID, query: str, *, limit: int = 5
) -> list[KnowledgeDocument]:
    """Return the most relevant active knowledge documents for ``query``."""
    query = (query or "").strip()
    if not query:
        return []

    active = (
        KnowledgeDocument.business_id == business_id,
        KnowledgeDocument.active.is_(True),
    )

    # 1. PostgreSQL full text search — ``websearch_to_tsquery`` never errors on
    #    arbitrary user input.
    document_vector = func.to_tsvector(
        "english",
        func.concat(KnowledgeDocument.title, " ", KnowledgeDocument.content),
    )
    tsquery = func.websearch_to_tsquery("english", query)
    rank = func.ts_rank(document_vector, tsquery)
    rows = list(
        db.execute(
            select(KnowledgeDocument)
            .where(*active, document_vector.op("@@")(tsquery))
            .order_by(rank.desc())
            .limit(limit)
        ).scalars()
    )
    if rows:
        return rows

    # 2. Fallback — match any significant token with ILIKE.
    tokens = _tokens(query)[:6]
    if not tokens:
        return []
    conditions = [
        or_(
            KnowledgeDocument.title.ilike(f"%{token}%"),
            KnowledgeDocument.content.ilike(f"%{token}%"),
        )
        for token in tokens
    ]
    return list(
        db.execute(
            select(KnowledgeDocument)
            .where(*active, or_(*conditions))
            .order_by(KnowledgeDocument.title)
            .limit(limit)
        ).scalars()
    )


def category_values() -> list[str]:
    return [category.value for category in KnowledgeCategory]
