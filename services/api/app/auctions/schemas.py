from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import Field, model_validator
from app.masters.schemas import Input


class Command(Input):
    command_id: UUID


class Version(Command):
    version: int = Field(ge=1)
    note: str = Field(default='', max_length=2000)


class Invite(Command):
    revision: int = Field(ge=1)
    supplier_id: UUID
    contact_id: UUID


class CategoryCoverage(Input):
    product_category_id: UUID
    supplier_category_id: UUID


class Qualification(Version):
    decision: Literal['qualified','rejected','pending']
    coverage: list[CategoryCoverage] = Field(default_factory=list,max_length=200)


class Participation(Version):
    decision: Literal['confirm','decline']
    accept_terms: bool = False
    terms_digest: str = Field(default='',max_length=64)


class QuestionInput(Command):
    question: str = Field(min_length=5,max_length=4000)


class Answer(Version):
    answer: str = Field(min_length=5,max_length=4000)


class LotBid(Input):
    lot: int = Field(ge=0,le=199)
    amount: str = Field(min_length=1,max_length=40)


class BidInput(Command):
    revision: int = Field(ge=1)
    sequence: int = Field(ge=1)
    prices: list[LotBid] = Field(min_length=1,max_length=200)
    breakdown: list['BidLotBreakdown'] = Field(default_factory=list,max_length=200)


class BidItem(Input):
    source_line_id: UUID
    unit_price: Decimal = Field(ge=0,le=999999999999,max_digits=18,decimal_places=6)


class BidLotBreakdown(Input):
    lot: int = Field(ge=0,le=199)
    items: list[BidItem] = Field(min_length=1,max_length=200)
    freight: Decimal = Field(default=Decimal(0),ge=0,le=999999999999,max_digits=14,decimal_places=2)
    other_charges: Decimal = Field(default=Decimal(0),ge=0,le=999999999999,max_digits=14,decimal_places=2)


class AwardInput(Version):
    bid_id: UUID
    justification: str = Field(min_length=5,max_length=2000)


class LiveControl(Command):
    revision: int = Field(ge=1)
    sequence: int = Field(ge=1)
    action: Literal['pause','resume','cancel','extend','close']
    note: str = Field(min_length=5,max_length=2000)


class Lot(Input):
    name: str = Field(min_length=1, max_length=120)
    source_line_ids: list[UUID] = Field(min_length=1, max_length=200)
    specifications: str = Field(min_length=1, max_length=4000)
    starting_price: Decimal = Field(gt=0, max_digits=18, decimal_places=2)


class SavingsBaseline(Input):
    amount: Decimal = Field(gt=0,le=999999999999,max_digits=14,decimal_places=2)
    reference: str = Field(min_length=5,max_length=500)
    recorded_on: date
    basis: Literal['net_delivered_same_basket_excluding_gst'] = 'net_delivered_same_basket_excluding_gst'


class Configuration(Command):
    version: int | None = Field(default=None, ge=1)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default='', max_length=4000)
    commercial_terms: str = Field(default='Delivered to receiving warehouse; freight and other charges included; GST excluded; fixed payment terms.', min_length=1, max_length=4000)
    bid_coverage: Literal['all_lots'] = 'all_lots'
    reduction_basis: Literal['own_previous_lot_bid'] = 'own_previous_lot_bid'
    interruption_policy: Literal['pause_remaining_time'] = 'pause_remaining_time'
    evaluation_policy: Literal['delivered_net_full_basket_v1'] | None = None
    charges_tax_rate: Decimal = Field(default=Decimal(0),ge=0,le=100,max_digits=7,decimal_places=4)
    savings_baseline: SavingsBaseline | None = None
    owner_id: UUID
    source_id: UUID
    payment_term_id: UUID
    required_on: date
    opens_at: datetime
    closes_at: datetime
    timezone: str = Field(default='Asia/Kolkata', max_length=80)
    minimum_suppliers: int = Field(default=2, ge=2, le=100)
    tie_break: Literal['first_accepted'] = 'first_accepted'
    reduction_type: Literal['amount', 'percent'] = 'amount'
    minimum_reduction: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    extension_window_seconds: int = Field(default=120, ge=0, le=3600)
    extension_duration_seconds: int = Field(default=120, ge=0, le=3600)
    maximum_extensions: int = Field(default=5, ge=0, le=100)
    lots: list[Lot] = Field(min_length=1, max_length=200)
    # What bidders see live: their own rank only, or also the current lowest bid (never who placed it).
    visibility: Literal['rank_only', 'best_price_and_rank'] = 'best_price_and_rank'
    # Contract terms, accepted by bidders with the auction and carried unchanged into the contract / PO.
    contract_type: Literal['po', 'contract', 'framework'] = 'contract'
    delivery_terms: Literal['FOR destination', 'FOR origin', 'DDP', 'DAP', 'EXW', 'FOB'] = 'FOR destination'
    warranty: str = Field(default='', max_length=1000)
    scope: str = Field(default='', max_length=4000)
    conditions: str = Field(default='', max_length=8000)
    effective_on: date | None = None  # empty: the contract takes effect when the supplier signs it
    # BIDNET rule values for this auction (within the company ranges; locked company rules cannot change). Frozen at publication.
    bidnet_rules: dict[str, Any] | None = None

    @model_validator(mode='after')
    def rules(self):
        try: ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError): raise ValueError('Choose a valid IANA timezone, for example Asia/Kolkata.')
        if any(d.tzinfo is None or d.utcoffset() is None for d in (self.opens_at, self.closes_at)):
            raise ValueError('Opening and closing times must include a UTC offset.')
        if self.closes_at <= self.opens_at: raise ValueError('Closing time must follow opening time.')
        if self.required_on < self.closes_at.astimezone(ZoneInfo(self.timezone)).date(): raise ValueError('Delivery cannot be required before the auction closes.')
        if self.reduction_type == 'percent' and self.minimum_reduction >= 100: raise ValueError('Percentage reduction must be below 100%.')
        if self.reduction_type == 'amount' and any(l.starting_price <= self.minimum_reduction for l in self.lots):
            raise ValueError('The reduction must be smaller than each lot starting price.')
        if self.maximum_extensions:
            if not self.extension_window_seconds or self.extension_duration_seconds < self.extension_window_seconds:
                raise ValueError('Enabled extensions require a positive window and a duration at least as long as that window.')
        elif self.extension_window_seconds or self.extension_duration_seconds:
            raise ValueError('Set the extension window and duration to zero when extensions are disabled.')
        latest_close=self.closes_at+timedelta(seconds=self.extension_duration_seconds*self.maximum_extensions)
        if latest_close.astimezone(ZoneInfo(self.timezone)).date()>self.required_on:raise ValueError('Required delivery date must allow the full published extension budget.')
        if self.extension_window_seconds > (self.closes_at-self.opens_at).total_seconds(): raise ValueError('Extension window exceeds the auction duration.')
        if len({l.name.casefold() for l in self.lots}) != len(self.lots): raise ValueError('Use distinct lot names.')
        if self.effective_on and self.effective_on < self.closes_at.astimezone(ZoneInfo(self.timezone)).date():raise ValueError('The contract cannot take effect before the auction closes.')
        return self
