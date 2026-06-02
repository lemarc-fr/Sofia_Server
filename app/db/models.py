from datetime import datetime
from typing import Optional
from sqlmodel import Field, SQLModel


# ---------------------------------------------------------------------------
# PN table
# ---------------------------------------------------------------------------

class PnRecord(SQLModel, table=True):
    """Physical Notification record.

    Primary key: (bmu_id, time_from) — une notification remplace la précédente
    pour le même BMU + fenêtre temporelle.
    """

    __tablename__ = "pn"

    # Composite PK géré via index unique ; SQLModel exige un PK simple ou composé.
    # On utilise une PK composite string+datetime.
    bmu_id: str = Field(
        primary_key=True,
        max_length=32,
        description="BMU identifier",
    )
    time_from: datetime = Field(
        primary_key=True,
        description="Start of the half-hour window (UTC)",
    )
    time_to: datetime = Field(
        description="End of the half-hour window (UTC)",
    )
    settlement_period: int = Field(
        description="Settlement period number (1–50)",
    )
    level_mw: float = Field(
        description="PN level in MW",
    )
    source: str = Field(
        default="pn",
        max_length=16,
        description="Data source tag",
    )

    # Pas besoin d'index explicite sur (bmu_id) : SQLModel/SQLAlchemy
    # crée automatiquement un index sur le PK composite qui couvre
    # les requêtes filtrées par bmu_id en tête.
    # Index supplémentaire sur time_from seul pour les range queries.
    class Config:
        # SQLAlchemy table args passés via __table_args__ ci-dessous
        pass


# Index supplémentaire déclaré après la classe (SQLAlchemy-style)
from sqlalchemy import Index  # noqa: E402

pn_idx_time_from = Index("ix_pn_time_from", PnRecord.__table__.c.time_from)  # type: ignore[attr-defined]
pn_idx_bmu_time = Index(
    "ix_pn_bmu_time_range",
    PnRecord.__table__.c.bmu_id,  # type: ignore[attr-defined]
    PnRecord.__table__.c.time_from,  # type: ignore[attr-defined]
    PnRecord.__table__.c.time_to,  # type: ignore[attr-defined]
)


# ---------------------------------------------------------------------------
# REMIT table
# ---------------------------------------------------------------------------

class RemitRecord(SQLModel, table=True):
    """REMIT unavailability notice."""

    __tablename__ = "remit"

    # id est fourni par l'API (entier Elexon), on l'utilise comme PK.
    id: int = Field(primary_key=True)
    mrid: str = Field(max_length=128)
    revision_number: int = Field(default=0)
    bmu_id: str = Field(max_length=32, index=True)
    participant_id: str = Field(max_length=64, default="")
    asset_id: str = Field(max_length=64, default="")
    asset_type: str = Field(max_length=64, default="")
    unavailability_type: str = Field(max_length=64, default="")
    event_type: str = Field(max_length=128, default="")
    message_type: str = Field(max_length=128, default="")
    message_heading: str = Field(max_length=256, default="")
    fuel_type: str = Field(max_length=64, default="")
    normal_capacity_mw: Optional[float] = Field(default=None)
    available_capacity_mw: Optional[float] = Field(default=None)
    unavailable_capacity_mw: Optional[float] = Field(default=None)
    event_status: str = Field(max_length=32, default="", index=True)
    event_start_time: Optional[datetime] = Field(default=None)
    event_end_time: Optional[datetime] = Field(default=None)
    duration_uncertainty: str = Field(max_length=64, default="")
    cause: str = Field(max_length=128, default="")
    related_information: str = Field(default="")
    publish_time: Optional[datetime] = Field(default=None)
    created_time: Optional[datetime] = Field(default=None)
    outage_profile: str = Field(default="")   # JSON string
    raw_json: str = Field(default="")         # JSON string brut


# Index composite pour les requêtes "active remits par BMU"
remit_idx_bmu_status = Index(
    "ix_remit_bmu_status",
    RemitRecord.__table__.c.bmu_id,    # type: ignore[attr-defined]
    RemitRecord.__table__.c.event_status,  # type: ignore[attr-defined]
)


# ---------------------------------------------------------------------------
# WEATHER table
# ---------------------------------------------------------------------------

class WeatherRecord(SQLModel, table=True):
    """Weather forecast and history records from Open-Meteo."""

    __tablename__ = "weather"

    time_from: datetime = Field(
        primary_key=True,
        description="Start of weather window (UTC)",
    )
    time_to: datetime = Field(
        description="End of weather window (UTC)",
    )
    wind_speed_120m: float = Field(
        description="Wind speed at 120m",
    )
    wind_speed_180m: float = Field(
        description="Wind speed at 180m",
    )
    source: str = Field(
        default="weather",
        max_length=32,
        description="Data source tag",
    )


weather_idx_time_to = Index("ix_weather_time_to", WeatherRecord.__table__.c.time_to)  # type: ignore[attr-defined]