from decimal import Decimal
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.core.config import Settings
from app.modules.auth.schemas import RegisterRequest
from app.modules.conversations.models import Conversation, ConversationChannel
from app.modules.demo.seed import DEMO_ORGANIZATION_ID, create_demo_staff, seed_demo_store
from app.modules.orders.models import Order
from app.modules.organizations.models import Organization
from app.modules.products.models import InventoryLog, Product

STORE = "/api/v1/demo/store"
TURNS = "/api/v1/demo/turns"
BROWSER = {"X-Demo-Session": "a" * 64}
OTHER_BROWSER = {"X-Demo-Session": "b" * 64}


@pytest.fixture
async def seeded_demo(test_settings: Settings, async_db_engine: AsyncEngine) -> None:
    test_settings.DEMO_ENABLED = True
    sessions = async_sessionmaker(async_db_engine)
    async with sessions.begin() as session:
        await seed_demo_store(session)
        await seed_demo_store(session)


async def test_disabled_then_unseeded(async_client: AsyncClient, test_settings: Settings) -> None:
    disabled = await async_client.get(STORE)
    assert disabled.status_code == 404
    assert disabled.json()["error"]["code"] == "DEMO_DISABLED"
    test_settings.DEMO_ENABLED = True
    unseeded = await async_client.get(STORE)
    assert unseeded.status_code == 404
    assert unseeded.json()["error"]["code"] == "DEMO_NOT_SEEDED"


@pytest.mark.usefixtures("seeded_demo")
async def test_guided_agent_retry_and_browser_isolation(async_client: AsyncClient) -> None:
    store = await async_client.get(STORE)
    assert store.status_code == 200
    assert store.headers["cache-control"] == "no-store"
    assert len(store.json()["products"]) == 3
    assert store.json()["mode"] == "guided"
    turn = {
        "request_id": str(uuid4()),
        "action": {"kind": "chat", "text": "Compare the Ridge Daypack and Summit Flask"},
    }
    first = await async_client.post(TURNS, headers=BROWSER, json=turn)
    assert first.status_code == 200, first.text
    snapshot = first.json()
    assert len(snapshot["messages"]) == 2
    assert "Ridge Daypack" in snapshot["messages"][1]["text"]
    assert "Summit Flask" in snapshot["messages"][1]["text"]
    assert "Camp Lantern" not in snapshot["messages"][1]["text"]
    assert snapshot["messages"][1]["activity"] == ["Catalog checked"]
    assert (await async_client.post(TURNS, headers=BROWSER, json=turn)).json() == snapshot
    assert (await async_client.get(STORE, headers=BROWSER)).json()["session"] == snapshot
    assert (await async_client.get(STORE, headers=OTHER_BROWSER)).json()["session"][
        "messages"
    ] == []
    assert (await async_client.get(STORE, headers={"X-Demo-Session": "short"})).status_code == 422


@pytest.mark.usefixtures("seeded_demo")
async def test_checkout_uses_catalog_and_keeps_stock_unchanged(
    async_client: AsyncClient, async_db_engine: AsyncEngine
) -> None:
    products = (await async_client.get(STORE)).json()["products"]
    flask = next(product for product in products if product["sku"] == "FLASK")
    lantern = next(product for product in products if product["sku"] == "LANTERN")
    sessions = async_sessionmaker(async_db_engine)
    foreign_id, foreign_org = uuid4(), uuid4()
    async with sessions.begin() as session:
        session.add(Organization(id=foreign_org, name="Private Store", slug="private-store"))
        await session.flush()
        session.add(
            Product(
                id=foreign_id,
                organization_id=foreign_org,
                title="Private Item",
                sku="PRIVATE",
                price=Decimal("1.00"),
                stock_quantity=5,
            )
        )

    async def checkout(product_id: str, quantity: int) -> tuple[int, dict]:
        response = await async_client.post(
            TURNS,
            headers=BROWSER,
            json={
                "request_id": str(uuid4()),
                "action": {
                    "kind": "checkout",
                    "items": [{"product_id": product_id, "quantity": quantity}],
                },
            },
        )
        return response.status_code, response.json()

    assert (await checkout(str(foreign_id), 1))[0] == 404
    assert (await checkout(lantern["id"], 1))[1]["error"]["code"] == "INSUFFICIENT_STOCK"
    assert (await checkout(flask["id"], 0))[0] == 422
    status, snapshot = await checkout(flask["id"], 2)
    assert status == 200, snapshot
    assert snapshot["messages"][1]["receipt"]["total"] == "56.00"
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(Order)) == 0
        assert await session.scalar(select(func.count()).select_from(InventoryLog)) == 0
        assert (
            await session.scalar(select(Product.stock_quantity).where(Product.sku == "FLASK")) == 4
        )
        assert await session.scalar(select(Conversation.channel)) == ConversationChannel.WEB


@pytest.mark.usefixtures("seeded_demo")
async def test_handoff_pauses_ai_and_staff_reply_reaches_browser(
    async_client: AsyncClient, async_db_engine: AsyncEngine
) -> None:
    login = {"email": "trail-staff@example.com", "password": "demo-test-password"}
    async with async_sessionmaker(async_db_engine).begin() as database:
        await create_demo_staff(
            database,
            RegisterRequest(**login, full_name="Staff", organization_name="Trail Supply"),
        )
    response = await async_client.post(
        TURNS, headers=BROWSER, json={"request_id": str(uuid4()), "action": {"kind": "handoff"}}
    )
    assert response.status_code == 200, response.text
    snapshot = response.json()
    assert snapshot["handed_off"] is True
    followup = await async_client.post(
        TURNS,
        headers=BROWSER,
        json={"request_id": str(uuid4()), "action": {"kind": "chat", "text": "Hello staff"}},
    )
    assert followup.json()["messages"][-1]["role"] == "customer"
    auth = await async_client.post("/api/v1/auth/login", json=login)
    assert auth.status_code == 200, auth.text
    assert auth.json()["organization"]["id"] == str(DEMO_ORGANIZATION_ID)
    reply = await async_client.post(
        f"/api/v1/conversations/{snapshot['conversation_id']}/messages",
        headers={"Authorization": f"Bearer {auth.json()['access_token']}"},
        json={"text_body": "Hi, I can help with that."},
    )
    assert reply.status_code == 201, reply.text
    browser = await async_client.get(STORE, headers=BROWSER)
    assert browser.json()["session"]["messages"][-1]["role"] == "staff"
