"""Request models (pydantic). They validate input before it reaches the database.

A blank string from a form field is treated as "not provided" (None).
"""
from datetime import date
from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator


def _blank(value):
    return None if isinstance(value, str) and value.strip() == "" else value


# Reusable field types
Money = Annotated[Optional[Annotated[float, Field(ge=0, le=10_000_000)]], BeforeValidator(_blank)]
MoneyRequired = Annotated[float, BeforeValidator(_blank), Field(ge=0, le=10_000_000)]
OptDate = Annotated[Optional[date], BeforeValidator(_blank)]
ShortText = Annotated[Optional[Annotated[str, Field(max_length=300)]], BeforeValidator(_blank)]
LongText = Annotated[Optional[Annotated[str, Field(max_length=5000)]], BeforeValidator(_blank)]


class Base(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True, allow_inf_nan=False)


# ---------------------------------------------------------------- items
class ItemCreate(Base):
    title: str = Field(min_length=1, max_length=200)
    asset_tag: Annotated[Optional[Annotated[str, Field(max_length=40, pattern=r"^\S+$")]], BeforeValidator(_blank)] = None   # blank = generate one
    category_id: int
    status: str = "acquired"
    condition_id: Optional[int] = None
    cost: Money = None
    other_cost: Money = None                # parts, repairs, shipping to you (on top of cost)
    asking_price: Money = None
    min_offer: Money = None
    quantity: int = Field(default=1, ge=1, le=100_000)
    serial: ShortText = None
    location: ShortText = None
    notes: LongText = None                  # internal, never in the listing text
    listing_notes: LongText = None          # copied with the listing text
    date_acquired: OptDate = None
    specs: dict[str, Any] = {}


class ItemUpdate(Base):
    """PATCH: only the fields that are sent are changed."""
    title: Optional[Annotated[str, Field(min_length=1, max_length=200)]] = None
    category_id: Optional[int] = None
    status: Optional[str] = None
    condition_id: Optional[int] = None
    cost: Money = None
    other_cost: Money = None                # parts, repairs, shipping to you (on top of cost)
    asking_price: Money = None
    min_offer: Money = None
    quantity: Optional[Annotated[int, Field(ge=1, le=100_000)]] = None
    serial: ShortText = None
    location: ShortText = None
    notes: LongText = None                  # internal, never in the listing text
    listing_notes: LongText = None          # copied with the listing text
    date_acquired: OptDate = None
    specs: Optional[dict[str, Any]] = None  # only the ones to change; null clears one


class ItemBulk(Base):
    """POST /api/items/bulk: one change for many items. Only the fields that are sent are changed."""
    ids: Annotated[list[int], Field(min_length=1, max_length=2000)]
    status: Optional[str] = None
    condition_id: Optional[int] = None
    cost: Money = None
    other_cost: Money = None                # parts, repairs, shipping to you (on top of cost)
    asking_price: Money = None
    min_offer: Money = None
    location: ShortText = None
    date_acquired: OptDate = None


class CopiesIn(Base):
    """POST /api/items/{id}/copies: one new item per serial ("" = no serial number)."""
    serials: Annotated[list[Annotated[str, Field(max_length=300)]], Field(min_length=1, max_length=200)]
    cost: Money = None                      # left out = same as the original
    other_cost: Money = None                # left out = none: parts bought for one laptop are not in the others
    date_acquired: OptDate = None           # left out = same as the original
    photos: bool = True


# ---------------------------------------------------------------- listings
def _check_url(value):
    if value is not None and not value.lower().startswith(("http://", "https://")):
        raise ValueError("Link must start with http:// or https://")
    return value


class ListingCreate(Base):
    platform_id: int
    url: Annotated[Optional[Annotated[str, Field(max_length=500)]], BeforeValidator(_blank)] = None
    price: Money = None
    listed_at: OptDate = None

    check_url = field_validator("url")(_check_url)


class ListingUpdate(Base):
    url: Annotated[Optional[Annotated[str, Field(max_length=500)]], BeforeValidator(_blank)] = None
    price: Money = None
    active: Optional[bool] = None

    check_url = field_validator("url")(_check_url)


# ---------------------------------------------------------------- sales
class SaleIn(Base):
    platform_id: Optional[int] = None
    quantity: int = Field(default=1, ge=1, le=100_000)
    sold_price: MoneyRequired                      # total received for these units
    shipping_charged: Money = 0                    # what the buyer paid you for shipping
    shipping_cost: Money = 0                       # what the label actually cost you
    fee_pct: Annotated[float, BeforeValidator(lambda v: 0 if _blank(v) is None else v), Field(ge=0, le=100)] = 0
    fee_fixed: Money = 0
    fee_amount: Money = None                       # optional manual override of the whole fee
    sold_at: OptDate = None
    shipped: bool = False


class SaleUpdate(Base):
    """PATCH /api/sales/{id}: "Mark shipped" without opening the whole sale."""
    shipped: bool


# ---------------------------------------------------------------- settings: lists, categories, fields, platforms
Name = Annotated[str, Field(min_length=1, max_length=100)]


class NameIn(Base):
    name: Name


class ListUpdate(Base):
    name: Optional[Name] = None
    manual: Optional[bool] = None


class ListCreate(Base):
    name: Name
    manual: bool = False


class OptionIn(Base):
    value: Name


class OptionUpdate(Base):
    value: Optional[Name] = None
    archived: Optional[bool] = None


class MergeIn(Base):
    into_id: int


class ReorderIn(Base):
    ids: list[int]


class CategoryUpdate(Base):
    name: Optional[Name] = None
    track_units: Optional[bool] = None


class CategoryCreate(Base):
    name: Name
    copy_from: Optional[int] = None
    track_units: bool = False


class FieldCreate(Base):
    label: Name
    type: Literal["dropdown", "text", "number", "yesno"]
    list_id: Optional[int] = None
    in_title: bool = False
    category_ids: list[int] = []
    all_categories: bool = False


class FieldUpdate(Base):
    label: Optional[Name] = None
    list_id: Optional[int] = None


class FieldLink(Base):
    in_title: Optional[bool] = None


class PlatformCreate(Base):
    name: Name
    fee_pct: Annotated[float, BeforeValidator(lambda v: 0 if _blank(v) is None else v), Field(ge=0, le=100)] = 0
    fee_fixed: Money = 0


class PlatformUpdate(Base):
    name: Optional[Name] = None
    fee_pct: Optional[Annotated[float, Field(ge=0, le=100)]] = None
    fee_fixed: Money = None
    archived: Optional[bool] = None


# ---------------------------------------------------------------- settings: general preferences
class SettingsUpdate(Base):
    default_status: Optional[Literal["acquired", "ready", "listed"]] = None
    default_platform_id: Optional[int] = None          # send null to clear
    currency: Optional[Literal["CAD", "USD", "EUR", "GBP", "AUD"]] = None
    stale_days: Optional[Annotated[int, Field(ge=1, le=3650)]] = None
    public_url: Optional[Annotated[str, Field(max_length=200)]] = None             # address printed in QR codes; "" = use the browser's

    @field_validator("public_url")
    @classmethod
    def _public_url(cls, v):
        v = (v or "").strip().rstrip("/")
        if v and (not v.lower().startswith(("http://", "https://")) or any(c.isspace() for c in v)):
            raise ValueError("Address must start with http:// or https:// and have no spaces")
        return v
