"""Pydantic schemas pour validation et sérialisation API.

Séparés des modèles SQLModel pour garder un contrôle fin sur ce qui
est exposé (ex : raw_json exclu des réponses par défaut).

Les réponses des séries gardent time_to, settlement_period et source, qui ne
sont plus stockés mais déduits de time_from : les apps déjà installées lisent
ces champs.
"""

from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, field_validator, Field

from app.utils import BMU_IDS


# ---------------------------------------------------------------------------
# PN schemas
# ---------------------------------------------------------------------------

class PnBase(BaseModel):
    bmu_id: str
    time_from: datetime
    level_mw: float

    @field_validator("bmu_id")
    @classmethod
    def bmu_id_must_be_known(cls, v: str) -> str:
        if v not in BMU_IDS:
            raise ValueError(f"bmu_id '{v}' not in allowed list: {BMU_IDS}")
        return v


class PnCreate(PnBase):
    """Payload entrant pour upsert."""
    pass


class PnResponse(BaseModel):
    """Réponse API (champs dans l'ordre historique)."""
    bmu_id: str
    time_from: datetime
    time_to: datetime
    settlement_period: int
    level_mw: float
    source: str = "pn"

    model_config = {"from_attributes": True}


class PnDateRange(BaseModel):
    oldest: Optional[datetime]
    latest: Optional[datetime]


class PnLatestSettlementPeriod(BaseModel):
    bmu_id: str
    settlement_period: Optional[int]
    time_from: Optional[datetime]


class PnTopProductionPoint(BaseModel):
    max_mw: float = 0.0
    max_date: Optional[datetime] = None


class PnTopProductionWindows(BaseModel):
    all_time: PnTopProductionPoint = Field(description="Top production for all available data.")
    last_7_days: PnTopProductionPoint = Field(description="Top production over the last 7 days.")
    last_30_days: PnTopProductionPoint = Field(description="Top production over the last 30 days.")
    last_90_days: PnTopProductionPoint = Field(description="Top production over the last 90 days.")


# ---------------------------------------------------------------------------
# REMIT schemas
# ---------------------------------------------------------------------------

class RemitBase(BaseModel):
    id: int
    mrid: str
    revision_number: int = 0
    bmu_id: str
    participant_id: str = ""
    asset_id: str = ""
    asset_type: str = ""
    unavailability_type: str = ""
    event_type: str = ""
    message_type: str = ""
    message_heading: str = ""
    fuel_type: str = ""
    normal_capacity_mw: Optional[float] = None
    available_capacity_mw: Optional[float] = None
    unavailable_capacity_mw: Optional[float] = None
    event_status: str = ""
    event_start_time: Optional[datetime] = None
    event_end_time: Optional[datetime] = None
    duration_uncertainty: str = ""
    cause: str = ""
    related_information: str = ""
    publish_time: Optional[datetime] = None
    created_time: Optional[datetime] = None
    outage_profile: str = ""
    raw_json: str = ""

    @field_validator("bmu_id")
    @classmethod
    def bmu_id_must_be_known(cls, v: str) -> str:
        if v not in BMU_IDS:
            raise ValueError(f"bmu_id '{v}' not in allowed list: {BMU_IDS}")
        return v


class RemitCreate(RemitBase):
    pass


class RemitResponse(BaseModel):
    """Réponse API — raw_json exclu pour alléger."""
    id: int
    mrid: str
    revision_number: int
    bmu_id: str
    participant_id: str
    asset_id: str
    unavailability_type: str
    event_type: str
    message_heading: str
    fuel_type: str
    normal_capacity_mw: Optional[float]
    available_capacity_mw: Optional[float]
    unavailable_capacity_mw: Optional[float]
    event_status: str
    event_start_time: Optional[datetime]
    event_end_time: Optional[datetime]
    cause: str
    related_information: str
    publish_time: Optional[datetime]
    outage_profile: str

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# WEATHER schemas
# ---------------------------------------------------------------------------

class WeatherBase(BaseModel):
    time_from: datetime
    wind_speed: float


class WeatherCreate(WeatherBase):
    pass


class WeatherResponse(BaseModel):
    """Réponse API (champs dans l'ordre historique)."""
    time_from: datetime
    time_to: datetime
    wind_speed: float
    source: str = "weather"

    model_config = {"from_attributes": True}

class WeatherDateRange(BaseModel):
    oldest: Optional[datetime]
    latest: Optional[datetime]


class WeatherLatestTimestamp(BaseModel):
    time_from: Optional[datetime]


class B1610Base(BaseModel):
    bmu_id: str
    time_from: datetime
    quantity: float

    @field_validator("bmu_id")
    @classmethod
    def bmu_id_must_be_known(cls, v: str) -> str:
        if v not in BMU_IDS:
            raise ValueError(f"bmu_id '{v}' not in allowed list: {BMU_IDS}")
        return v

class B1610TopProductionPoint(BaseModel):
    quantity: float = 0.0
    max_date: Optional[datetime] = None


class B1610TopProductionWindows(BaseModel):
    all_time: B1610TopProductionPoint = Field(description="Top production for all available data.")
    last_7_days: B1610TopProductionPoint = Field(description="Top production over the last 7 days.")
    last_30_days: B1610TopProductionPoint = Field(description="Top production over the last 30 days.")
    last_90_days: B1610TopProductionPoint = Field(description="Top production over the last 90 days.")

class B1610LatestSettlementPeriod(BaseModel):
    bmu_id: str
    settlement_period: Optional[int]
    time_from: Optional[datetime]

class B1610Create(B1610Base):
    """Payload entrant pour upsert."""
    pass

class B1610Response(BaseModel):
    """Réponse API (champs dans l'ordre historique)."""
    bmu_id: str
    time_from: datetime
    time_to: datetime
    quantity: float
    settlement_period: int

    model_config = {"from_attributes": True}

# ---------------------------------------------------------------------------
# MEL schemas
# ---------------------------------------------------------------------------

class MelCreate(BaseModel):
    bmu_id: str
    time_from: datetime
    level_mw: float

    @field_validator("bmu_id")
    @classmethod
    def bmu_id_must_be_known(cls, v: str) -> str:
        if v not in BMU_IDS:
            raise ValueError(f"bmu_id '{v}' not in allowed list: {BMU_IDS}")
        return v


class MelResponse(BaseModel):
    """Même forme que PnResponse (level_mw en MW)."""
    bmu_id: str
    time_from: datetime
    time_to: datetime
    settlement_period: int
    level_mw: float
    source: str = "mel"

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# UOU2T14D schemas
# ---------------------------------------------------------------------------

class UouCreate(BaseModel):
    bmu_id: str
    forecast_date: date
    output_usable: float
    publish_time: datetime

    @field_validator("bmu_id")
    @classmethod
    def bmu_id_must_be_known(cls, v: str) -> str:
        if v not in BMU_IDS:
            raise ValueError(f"bmu_id '{v}' not in allowed list: {BMU_IDS}")
        return v


class UouResponse(BaseModel):
    """Puissance utilisable prévue pour un jour (une unité, ou SOFIA_TOTAL)."""
    bmu_id: str
    forecast_date: date
    output_usable: float
    publish_time: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# AGWS schemas
# ---------------------------------------------------------------------------

class AgwsCreate(BaseModel):
    time_from: datetime
    psr_type: str
    quantity: float
    publish_time: datetime


class AgwsResponse(BaseModel):
    time_from: datetime
    time_to: datetime
    settlement_period: int
    psr_type: str
    quantity: float
    publish_time: datetime

    model_config = {"from_attributes": True}


class AgwsLatest(BaseModel):
    """Dernière demi-heure publiée, un champ par type (MW)."""
    time_from: Optional[datetime] = None
    wind_offshore_mw: Optional[float] = None
    wind_onshore_mw: Optional[float] = None
    solar_mw: Optional[float] = None
    publish_time: Optional[datetime] = None
