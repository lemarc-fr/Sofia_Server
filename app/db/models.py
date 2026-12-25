"""Tables (SQLite sur le Raspberry Pi, Postgres / Neon sur Vercel).

Les séries (pn, b1610, weather) ne stockent que le début de chaque pas de temps :
la fin (+30 min, +1 h pour le vent) et le numéro de settlement period s'en
déduisent (voir app.utils.settlement_period). Sous SQLite, ce sont des tables WITHOUT ROWID :
les lignes sont rangées directement dans l'index de la clé primaire.
"""

from datetime import date, datetime, timedelta
from typing import Optional
from sqlalchemy import DateTime
from sqlalchemy.types import TypeDecorator
from sqlmodel import Field, SQLModel

from app.utils import HALF_HOUR, SOFIA_TOTAL_ID, settlement_period as _settlement_period, utc_naive


class UtcDateTime(TypeDecorator):
    """Date stockée en UTC sans fuseau, quel que soit le fuseau de la valeur écrite.

    SQLite ignore le fuseau d'une valeur, mais Postgres la convertirait dans celui de la session.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else utc_naive(value)


class _HalfHourMixin:
    """Valeurs dérivées de time_from pour une ligne d'une demi-heure."""

    @property
    def time_to(self) -> datetime:
        return self.time_from + HALF_HOUR

    @property
    def settlement_period(self) -> int:
        return _settlement_period(self.time_from)


# ---------------------------------------------------------------------------
# PN table
# ---------------------------------------------------------------------------

class PnRecord(_HalfHourMixin, SQLModel, table=True):
    """Physical Notification : production annoncée, moyenne sur le settlement period."""

    __tablename__ = "pn"
    __table_args__ = {"sqlite_with_rowid": False}
    bmu_id: str = Field(
        primary_key=True,
        max_length=32,
        description="BMU identifier",
    )
    time_from: datetime = Field(
        sa_type=UtcDateTime,
        primary_key=True,
        description="Start of the settlement period (UTC)",
    )
    level_mw: float = Field(
        description="PN level in MW (mean over the settlement period)",
    )

# Index supplémentaire déclaré après la classe (SQLAlchemy-style)
from sqlalchemy import Index  # noqa: E402


# ---------------------------------------------------------------------------
# REMIT table
# ---------------------------------------------------------------------------

class RemitRecord(SQLModel, table=True):
    """REMIT unavailability notice."""

    __tablename__ = "remit"
    # Pas de longueur maximale : Postgres refuserait un texte Elexon trop long, SQLite non.

    id: int = Field()
    mrid: str = Field(primary_key=True)
    revision_number: int = Field(default=0)
    bmu_id: str = Field(index=True)
    participant_id: str = Field(default="")
    asset_id: str = Field(default="")
    asset_type: str = Field(default="")
    unavailability_type: str = Field(default="")
    event_type: str = Field(default="")
    message_type: str = Field(default="")
    message_heading: str = Field(default="")
    fuel_type: str = Field(default="")
    normal_capacity_mw: Optional[float] = Field(default=None)
    available_capacity_mw: Optional[float] = Field(default=None)
    unavailable_capacity_mw: Optional[float] = Field(default=None)
    event_status: str = Field(default="", index=True)
    event_start_time: Optional[datetime] = Field(sa_type=UtcDateTime, default=None)
    event_end_time: Optional[datetime] = Field(sa_type=UtcDateTime, default=None)
    duration_uncertainty: str = Field(default="")
    cause: str = Field(default="")
    related_information: str = Field(default="")
    publish_time: Optional[datetime] = Field(sa_type=UtcDateTime, default=None)
    created_time: Optional[datetime] = Field(sa_type=UtcDateTime, default=None)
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
    """Weather forecast and history records from Open-Meteo (hourly)."""

    __tablename__ = "weather"
    __table_args__ = {"sqlite_with_rowid": False}

    time_from: datetime = Field(
        sa_type=UtcDateTime,
        primary_key=True,
        description="Start of the hour (UTC)",
    )
    wind_speed: float = Field(
        description="Wind speed in km/h",
    )

    @property
    def time_to(self) -> datetime:
        return self.time_from + timedelta(hours=1)


class B1610Record(_HalfHourMixin, SQLModel, table=True):
    """B1610 : production mesurée, en MWh sur le settlement period."""

    __tablename__ = "b1610"
    __table_args__ = {"sqlite_with_rowid": False}
    bmu_id: str = Field(
        primary_key=True,
        max_length=32,
        description="BMU identifier",
    )
    time_from: datetime = Field(
        sa_type=UtcDateTime,
        primary_key=True,
        description="Start of the settlement period (UTC)",
    )
    quantity: float = Field(
        description="MWh",
    )


# ---------------------------------------------------------------------------
# Sommes des 4 unités Sofia
# ---------------------------------------------------------------------------
# Recalculées à chaque écriture dans pn / b1610 (crud.refresh_*_totals) pour les
# périodes touchées : les apps lisent une série au lieu d'en additionner quatre.

class _TotalMixin(_HalfHourMixin):
    @property
    def bmu_id(self) -> str:
        return SOFIA_TOTAL_ID


class PnTotalRecord(_TotalMixin, SQLModel, table=True):
    """Somme des PN des unités Sofia par settlement period."""

    __tablename__ = "pn_total"
    __table_args__ = {"sqlite_with_rowid": False}
    time_from: datetime = Field(
        sa_type=UtcDateTime,
        primary_key=True,
        description="Start of the settlement period (UTC)",
    )
    level_mw: float = Field(description="Sum of the units' PN, MW")
    units: int = Field(description="Number of units in the sum")


class B1610TotalRecord(_TotalMixin, SQLModel, table=True):
    """Somme des B1610 des unités Sofia par settlement period."""

    __tablename__ = "b1610_total"
    __table_args__ = {"sqlite_with_rowid": False}
    time_from: datetime = Field(
        sa_type=UtcDateTime,
        primary_key=True,
        description="Start of the settlement period (UTC)",
    )
    quantity: float = Field(description="Sum of the units' B1610, MWh")
    units: int = Field(description="Number of units in the sum")


# ---------------------------------------------------------------------------
# MEL (Maximum Export Limit)
# ---------------------------------------------------------------------------

class MelRecord(_HalfHourMixin, SQLModel, table=True):
    """MEL : puissance maximale exportable déclarée, moyenne sur le settlement period."""

    __tablename__ = "mel"
    __table_args__ = {"sqlite_with_rowid": False}
    bmu_id: str = Field(
        primary_key=True,
        max_length=32,
        description="BMU identifier",
    )
    time_from: datetime = Field(
        sa_type=UtcDateTime,
        primary_key=True,
        description="Start of the settlement period (UTC)",
    )
    level_mw: float = Field(
        description="MEL in MW (mean over the settlement period)",
    )


class MelTotalRecord(_TotalMixin, SQLModel, table=True):
    """Somme des MEL des unités Sofia par settlement period."""

    __tablename__ = "mel_total"
    __table_args__ = {"sqlite_with_rowid": False}
    time_from: datetime = Field(
        sa_type=UtcDateTime,
        primary_key=True,
        description="Start of the settlement period (UTC)",
    )
    level_mw: float = Field(description="Sum of the units' MEL, MW")
    units: int = Field(description="Number of units in the sum")


# ---------------------------------------------------------------------------
# UOU2T14D : puissance utilisable prévue, J+2 à J+14
# ---------------------------------------------------------------------------

class UouRecord(SQLModel, table=True):
    """Dernière prévision de puissance utilisable d'une unité pour un jour."""

    __tablename__ = "uou2t14d"
    __table_args__ = {"sqlite_with_rowid": False}
    bmu_id: str = Field(primary_key=True, max_length=32, description="BMU identifier")
    forecast_date: date = Field(primary_key=True, description="Day of the forecast")
    output_usable: float = Field(description="Output usable, MW")
    publish_time: datetime = Field(sa_type=UtcDateTime, description="Publication of this forecast (UTC)")


# ---------------------------------------------------------------------------
# AGWS : éolien et solaire de toute la Grande-Bretagne
# ---------------------------------------------------------------------------

class AgwsRecord(_HalfHourMixin, SQLModel, table=True):
    """Production nationale d'un type (Wind Offshore, Wind Onshore, Solar) sur un SP."""

    __tablename__ = "agws"
    __table_args__ = {"sqlite_with_rowid": False}
    time_from: datetime = Field(sa_type=UtcDateTime, primary_key=True, description="Start of the settlement period (UTC)")
    psr_type: str = Field(primary_key=True, max_length=32, description="Wind Offshore, Wind Onshore or Solar")
    quantity: float = Field(description="Generation, MW")
    publish_time: datetime = Field(sa_type=UtcDateTime, description="Publication of this value (UTC)")
