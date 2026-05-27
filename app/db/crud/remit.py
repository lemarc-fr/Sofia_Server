"""CRUD pour la table `remit`."""

from datetime import datetime, timezone
from typing import Optional

from sqlmodel import Session, select, col

from app.db.models import RemitRecord
from app.db.schemas import RemitCreate


# ---------------------------------------------------------------------------
# Insert / Upsert
# ---------------------------------------------------------------------------

def insert_remit(session: Session, data: RemitCreate) -> RemitRecord:
    """Insère un remit.

    Si un remit avec le même `id` existe déjà :
    - on le remplace si revision_number est supérieur ou égal.
    - on ignore sinon (revision plus ancienne).

    Retourne l'enregistrement final en base.
    """
    existing = session.get(RemitRecord, data.mrid)

    if existing:
        if data.revision_number >= existing.revision_number:
            # Mettre à jour tous les champs
            for field, value in data.model_dump().items():
                setattr(existing, field, value)
            session.add(existing)
            session.commit()
            session.refresh(existing)
        return existing

    record = RemitRecord(**data.model_dump())
    session.add(record)
    session.commit()
    session.refresh(record)
    return record


def insert_remit_bulk(session: Session, records: list[RemitCreate]) -> int:
    """Upsert en lot. Retourne le nombre d'enregistrements traités."""
    for item in records:
        insert_remit(session, item)
    return len(records)


# ---------------------------------------------------------------------------
# Requêtes
# ---------------------------------------------------------------------------

def get_active_remits(
    session: Session,
    bmu_id: str,
    reference_time: Optional[datetime] = None,
) -> list[RemitRecord]:
    """Retourne les REMIT actifs pour un BMU.

    Un REMIT est considéré actif si :
      - event_status == 'Active'
      - event_end_time est NULL ou > reference_time

    reference_time : moment de référence (défaut = maintenant UTC).
    """
    if reference_time is None:
        reference_time = datetime.now(timezone.utc)

    statement = (
        select(RemitRecord)
        .where(RemitRecord.bmu_id == bmu_id)
        .where(RemitRecord.event_status == "Active")
        .where(
            (RemitRecord.event_end_time == None)  # noqa: E711
            | (col(RemitRecord.event_end_time) > reference_time)
        )
        .order_by(col(RemitRecord.event_start_time))
    )
    return list(session.exec(statement).all())


def list_remits(
    session: Session,
    bmu_id: Optional[str] = None,
    event_status: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
) -> list[RemitRecord]:
    """Liste les REMIT avec filtres optionnels.

    Paramètres :
        bmu_id        : filtre sur l'unité (optionnel)
        event_status  : filtre sur le statut ex. 'Active', 'Dismissed' (optionnel)
        limit         : pagination (max enregistrements retournés)
        offset        : pagination (décalage)
    """
    statement = select(RemitRecord)

    if bmu_id:
        statement = statement.where(RemitRecord.bmu_id == bmu_id)
    if event_status:
        statement = statement.where(RemitRecord.event_status == event_status)

    statement = (
        statement
        .order_by(col(RemitRecord.publish_time).desc())
        .offset(offset)
        .limit(limit)
    )
    return list(session.exec(statement).all())


def get_remit_by_id(session: Session, remit_id: int) -> Optional[RemitRecord]:
    """Retourne un REMIT par son identifiant Elexon."""
    return session.get(RemitRecord, remit_id)