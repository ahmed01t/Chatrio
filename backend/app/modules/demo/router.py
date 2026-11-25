from typing import Annotated

from fastapi import APIRouter, Header, Request, Response

from app.api.dependencies import DBSession
from app.core.exceptions import NotFoundException
from app.modules.demo.schemas import DemoProduct, DemoSession, DemoStore, DemoTurn
from app.modules.demo.seed import DEMO_ORGANIZATION_ID
from app.modules.demo.service import demo_conversation, read_messages, run_turn, session_view
from app.modules.organizations.models import Organization
from app.modules.products.service import ProductService

router = APIRouter(prefix="/demo", tags=["Browser Demo"])
SESSION_HEADER = Header(alias="X-Demo-Session", pattern=r"^[a-f0-9]{64}$")
DemoToken = Annotated[str, SESSION_HEADER]
OptionalDemoToken = Annotated[str | None, SESSION_HEADER]


async def require_demo(request: Request, session: DBSession) -> None:
    if not request.app.state.settings.DEMO_ENABLED:
        raise NotFoundException("The browser demo is disabled on this server.", "DEMO_DISABLED")
    if await session.get(Organization, DEMO_ORGANIZATION_ID) is None:
        raise NotFoundException("The sample store has not been seeded yet.", "DEMO_NOT_SEEDED")


@router.get("/store", response_model=DemoStore)
async def read_demo_store(
    request: Request, response: Response, session: DBSession, token: OptionalDemoToken = None
) -> DemoStore:
    await require_demo(request, session)
    response.headers["Cache-Control"] = "no-store"
    products, _ = await ProductService.list_products(
        session, DEMO_ORGANIZATION_ID, is_active=True, page_size=12
    )
    conversation = await demo_conversation(session, token) if token else None
    snapshot = DemoSession()
    if conversation is not None:
        snapshot = session_view(conversation, await read_messages(session, conversation))
    return DemoStore(
        products=[
            DemoProduct.model_validate(item) for item in sorted(products, key=lambda p: p.title)
        ],
        mode="live" if request.app.state.settings.DEMO_LIVE_AI else "guided",
        session=snapshot,
    )


@router.post("/turns", response_model=DemoSession)
async def create_demo_turn(
    request: Request, response: Response, session: DBSession, turn: DemoTurn, token: DemoToken
) -> DemoSession:
    await require_demo(request, session)
    response.headers["Cache-Control"] = "no-store"
    conversation = await demo_conversation(session, token, create=True)
    if conversation is None:
        raise NotFoundException("The demo conversation is unavailable.")
    return await run_turn(session, conversation, turn, request.app.state.settings)
