from datetime import datetime, date
from typing import Optional
from pydantic import BaseModel, Field, computed_field, field_validator


class SourceBase(BaseModel):
    name: str
    default_fee_percent: Optional[float] = Field(None, ge=0, le=100, allow_inf_nan=False)
    clearing_days: Optional[int] = Field(None, ge=0)


class SourceCreate(SourceBase):
    pass


class SourceUpdate(BaseModel):
    """Only fields that are sent are changed; sending null clears a fee/days value."""
    name: Optional[str] = None
    default_fee_percent: Optional[float] = Field(None, ge=0, le=100, allow_inf_nan=False)
    clearing_days: Optional[int] = Field(None, ge=0)


class SourceOut(SourceBase):
    id: int
    created_at: datetime

    model_config = {"from_attributes": True}


class BankAccountBase(BaseModel):
    name: str


class BankAccountCreate(BankAccountBase):
    pass


class BankAccountOut(BankAccountBase):
    id: int
    created_at: datetime

    model_config = {"from_attributes": True}


class EntryBase(BaseModel):
    project_client_name: str
    gross_amount: float
    gross_currency: str = Field("USD", pattern=r"^[A-Z]{3}$")
    fx_rate: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    platform_fee: float = 0.0
    withdrawal_fee: float = 0.0
    source_id: Optional[int] = None
    bank_account_id: Optional[int] = None
    status: str = "Pending"
    date_received: Optional[date] = None
    date_available: Optional[date] = None
    date_expiry: Optional[date] = None
    current_location: Optional[str] = None
    date_withdrawn: Optional[date] = None
    date_cleared: Optional[date] = None
    invoice_ref: Optional[str] = None
    notes: Optional[str] = None


class EntryCreate(EntryBase):
    pass


class EntryUpdate(EntryBase):
    project_client_name: Optional[str] = None
    gross_amount: Optional[float] = None
    gross_currency: Optional[str] = Field(None, pattern=r"^[A-Z]{3}$")
    platform_fee: Optional[float] = None
    withdrawal_fee: Optional[float] = None
    status: Optional[str] = None

    @field_validator("project_client_name", "gross_amount", "gross_currency", "status")
    @classmethod
    def _not_null(cls, v):
        # omitted fields are left unchanged; an explicit null would violate a NOT NULL column
        if v is None:
            raise ValueError("cannot be null")
        return v


class EntryOut(EntryBase):
    id: int
    net_income: float
    created_at: datetime
    updated_at: datetime
    source: Optional[SourceOut] = None
    bank_account: Optional[BankAccountOut] = None

    model_config = {"from_attributes": True}


class SettingsBase(BaseModel):
    base_currency: str = Field("USD", pattern=r"^[A-Z]{3}$")


class SettingsOut(SettingsBase):
    id: int

    model_config = {"from_attributes": True}


class SettingsUpdate(BaseModel):
    base_currency: str = Field(pattern=r"^[A-Z]{3}$")


class ExpiryWarning(BaseModel):
    date: date
    net: float
    currency: str
    label: str


class PerSourceBreakdown(BaseModel):
    source_name: str
    total_gross: float
    total_net: float
    entry_count: int
    total_fees: float = 0.0
    fee_pct: float = 0.0


class AvailableEntry(BaseModel):
    id: int
    title: str
    source_name: str
    amount: float
    days_available: int


class StatusCounts(BaseModel):
    pending: int
    available: int
    withdrawn: int
    in_bank: int


class DashboardOut(BaseModel):
    total_gross_all_time: float
    total_net_all_time: float
    total_fees_all_time: float
    gross_this_month: float
    net_this_month: float
    fees_this_month: float
    cleared_this_month: float
    platform_fees_this_month: float
    withdrawal_fees_this_month: float
    per_source_breakdown: list[PerSourceBreakdown]
    status_counts: StatusCounts
    pending_net: float
    available_net: float
    withdrawn_net: float
    in_bank_net: float
    avg_days_to_clear: float
    avg_days_per_source: list[dict]
    missing_rate_count: int = 0
    base_currency: str
    available_overdue_amount: float
    available_overdue_days: int
    expiry_warnings: list["ExpiryWarning"] = []
    month: str = ""
    month_entry_count: int = 0
    month_platform_fees: float = 0.0
    month_withdrawal_fees: float = 0.0
    month_pending_net: float = 0.0
    month_available_net: float = 0.0
    month_withdrawn_net: float = 0.0
    month_in_bank_net: float = 0.0
    month_ready_source: Optional[str] = None
    avg_days_earned_to_bank: float = 0.0
    available_entries: list[AvailableEntry] = []
