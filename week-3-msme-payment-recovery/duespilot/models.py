"""Domain objects. Pydantic validates every field so bad data is caught at the door."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator


class Category(StrEnum):
    micro = "micro"
    small = "small"
    medium = "medium"


class Activity(StrEnum):
    manufacturing = "manufacturing"
    services = "services"
    trading = "trading"


class Relationship(StrEnum):
    strategic = "strategic"  # keep gentle: ladder capped at a firm reminder unless the owner overrides
    regular = "regular"


class BusinessProfile(BaseModel):
    name: str
    udyam_number: str
    category: Category
    activity: Activity
    udyam_registered_on: date
    city: str
    state: str
    gstin: str = ""
    owner_name: str = ""
    phone: str = ""
    email: str = ""
    address: str = ""


class Buyer(BaseModel):
    buyer_id: str
    name: str
    contact_name: str
    contact_role: str = "Accounts Payable"
    email: str
    phone: str = ""
    finance_email: str = ""  # used for the tax-deduction note (step 3)
    city: str = ""
    segment: str = ""
    relationship: Relationship = Relationship.regular
    is_company: bool = True  # companies must file MSME-1 half-yearly returns


class Payment(BaseModel):
    paid_on: date
    amount: Decimal = Field(gt=0)
    reference: str = ""


class Invoice(BaseModel):
    invoice_no: str
    buyer_id: str
    invoice_date: date
    delivery_date: date
    amount: Decimal = Field(gt=0, description="Invoice total incl. GST, in rupees")
    written_agreement: bool = False
    agreed_credit_days: int | None = Field(default=None, ge=0, le=365)
    objection_raised_on: date | None = None
    objection_resolved_on: date | None = None
    objection_note: str = ""
    credit_note_amount: Decimal = Decimal("0")
    payments: list[Payment] = []
    po_number: str = ""
    description: str = ""

    @field_validator("credit_note_amount")
    @classmethod
    def _non_negative(cls, v: Decimal) -> Decimal:
        if v < 0:
            raise ValueError("credit note amount cannot be negative")
        return v

    @model_validator(mode="after")
    def _dates_make_sense(self) -> Invoice:
        if self.delivery_date < self.invoice_date.replace(year=self.invoice_date.year - 1):
            raise ValueError("delivery date is more than a year before the invoice date")
        if self.objection_resolved_on and not self.objection_raised_on:
            raise ValueError("objection resolved date given without an objection date")
        if self.objection_raised_on and self.objection_raised_on < self.delivery_date:
            raise ValueError("objection raised before delivery")
        if self.objection_resolved_on and self.objection_raised_on and self.objection_resolved_on < self.objection_raised_on:
            raise ValueError("objection resolved before it was raised")
        if self.written_agreement and self.agreed_credit_days is None:
            raise ValueError("written agreement needs agreed_credit_days")
        if self.credit_note_amount > self.amount:
            raise ValueError("credit note larger than the invoice")
        return self

    @property
    def billed_net(self) -> Decimal:
        return self.amount - self.credit_note_amount
