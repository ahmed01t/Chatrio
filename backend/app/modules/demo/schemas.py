from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class DemoProduct(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sku: str
    title: str
    description: str | None
    price: Decimal
    currency: str
    stock_quantity: int


class ChatAction(BaseModel):
    kind: Literal["chat"]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]


class BasketItem(BaseModel):
    product_id: UUID
    quantity: int = Field(ge=1, le=12, strict=True)


class CheckoutAction(BaseModel):
    kind: Literal["checkout"]
    items: list[BasketItem] = Field(min_length=1, max_length=6)


class HandoffAction(BaseModel):
    kind: Literal["handoff"]


DemoAction = Annotated[ChatAction | CheckoutAction | HandoffAction, Field(discriminator="kind")]


class DemoTurn(BaseModel):
    request_id: UUID
    action: DemoAction


class ReceiptItem(BaseModel):
    title: str
    quantity: int
    unit_price: Decimal
    total: Decimal


class DemoReceipt(BaseModel):
    currency: str
    total: Decimal
    items: list[ReceiptItem]


class DemoMessage(BaseModel):
    id: UUID
    role: Literal["customer", "assistant", "staff", "system"]
    text: str
    activity: list[str] = Field(default_factory=list)
    receipt: DemoReceipt | None = None


class DemoSession(BaseModel):
    conversation_id: UUID | None = None
    messages: list[DemoMessage] = Field(default_factory=list)
    handed_off: bool = False


class DemoStore(BaseModel):
    products: list[DemoProduct]
    mode: Literal["guided", "live"]
    session: DemoSession
