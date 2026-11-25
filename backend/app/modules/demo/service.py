import asyncio
from hashlib import sha256
from uuid import UUID

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from openai import OpenAIError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppException, BadRequestException, ConflictException
from app.modules.ai.factory import get_chat_model
from app.modules.ai.graph import build_agent_graph
from app.modules.ai.tools import create_agent_tools
from app.modules.conversations.models import (
    Conversation,
    ConversationChannel,
    Message,
    MessageDirection,
    MessageSenderType,
)
from app.modules.conversations.schemas import ConversationTakeoverUpdate, MessageCreate
from app.modules.conversations.service import ConversationService, MessageService
from app.modules.customers.models import Customer
from app.modules.demo.agent import GuidedStoreModel
from app.modules.demo.schemas import (
    ChatAction,
    CheckoutAction,
    DemoMessage,
    DemoReceipt,
    DemoSession,
    DemoTurn,
    ReceiptItem,
)
from app.modules.demo.seed import DEMO_ORGANIZATION_ID, DEMO_ORGANIZATION_NAME
from app.modules.orders.schemas import OrderCreate, OrderItemCreate
from app.modules.orders.service import OrderService

MAX_TURNS = 12
ACTIVITY_LABELS = {"search_catalog": "Catalog checked", "get_product_details": "Product verified"}
ROLES = {
    MessageSenderType.CUSTOMER: "customer",
    MessageSenderType.AI_AGENT: "assistant",
    MessageSenderType.HUMAN_AGENT: "staff",
    MessageSenderType.SYSTEM: "system",
}


async def demo_conversation(
    session: AsyncSession, token: str, *, create: bool = False
) -> Conversation | None:
    """Derive a private conversation lookup from the anonymous browser capability."""
    conversation_id = UUID(bytes=sha256(f"chatrio-web-demo:{token}".encode()).digest()[:16])
    query = select(Conversation).where(
        Conversation.organization_id == DEMO_ORGANIZATION_ID,
        Conversation.id == conversation_id,
        Conversation.channel == ConversationChannel.WEB,
    )
    if create:
        query = query.with_for_update()
    conversation = await session.scalar(query)
    if conversation is not None or not create:
        return conversation

    try:
        async with session.begin_nested():
            customer = Customer(
                organization_id=DEMO_ORGANIZATION_ID,
                phone_number=f"web-{conversation_id.hex[:28]}",
                name="Demo visitor",
            )
            session.add(customer)
            await session.flush()
            conversation = Conversation(
                id=conversation_id,
                organization_id=DEMO_ORGANIZATION_ID,
                customer_id=customer.id,
                channel=ConversationChannel.WEB,
            )
            session.add(conversation)
            await session.flush()
    except IntegrityError:
        conversation = await session.scalar(query)
        if conversation is None:
            raise
    return conversation


def session_view(conversation: Conversation, messages: list[Message]) -> DemoSession:
    return DemoSession(
        conversation_id=conversation.id,
        handed_off=not conversation.is_ai_active,
        messages=[
            DemoMessage.model_validate(
                {
                    "id": message.id,
                    "role": ROLES[message.sender_type],
                    "text": message.text_body,
                    "activity": (message.raw_payload or {}).get("demo_activity", []),
                    "receipt": (message.raw_payload or {}).get("demo_receipt"),
                }
            )
            for message in messages
            if message.text_body
        ],
    )


async def read_messages(session: AsyncSession, conversation: Conversation) -> list[Message]:
    messages, _ = await MessageService.list_messages(session, DEMO_ORGANIZATION_ID, conversation.id)
    return list(messages)


async def agent_reply(
    session: AsyncSession,
    conversation: Conversation,
    history: list[Message],
    action: ChatAction,
    settings: Settings,
) -> tuple[str, list[str]]:
    tools = create_agent_tools(
        session, DEMO_ORGANIZATION_ID, conversation.customer_id, conversation.id
    )
    model = get_chat_model(settings) if settings.DEMO_LIVE_AI else GuidedStoreModel()
    graph = build_agent_graph(model, [tool for tool in tools if tool.name in ACTIVITY_LABELS])
    messages: list[BaseMessage] = []
    for message in history[-10:]:
        if message.text_body and message.sender_type == MessageSenderType.CUSTOMER:
            messages.append(HumanMessage(content=message.text_body))
        elif message.text_body and message.sender_type == MessageSenderType.AI_AGENT:
            messages.append(AIMessage(content=message.text_body))
    messages.append(HumanMessage(content=action.text))

    try:
        async with asyncio.timeout(15):
            result = await graph.ainvoke(
                {
                    "messages": messages,
                    "organization_id": DEMO_ORGANIZATION_ID,
                    "customer_id": conversation.customer_id,
                    "conversation_id": conversation.id,
                    "merchant_name": DEMO_ORGANIZATION_NAME,
                    "currency": "USD",
                }
            )
    except (TimeoutError, OpenAIError) as error:
        raise AppException(
            503, "DEMO_AGENT_UNAVAILABLE", "The assistant is unavailable. Try again."
        ) from error

    activity = [
        ACTIVITY_LABELS[msg.name]
        for msg in result["messages"]
        if isinstance(msg, ToolMessage) and msg.name in ACTIVITY_LABELS
    ]
    reply = str(result["final_response"]).strip()
    if not reply:
        raise AppException(
            503, "DEMO_AGENT_UNAVAILABLE", "The assistant returned an empty reply. Try again."
        )
    return reply, list(dict.fromkeys(activity))


async def preview_checkout(
    session: AsyncSession, conversation: Conversation, action: CheckoutAction
) -> DemoReceipt:
    if len({item.product_id for item in action.items}) != len(action.items):
        raise BadRequestException("Combine quantities for the same product.", "DEMO_DUPLICATE_ITEM")
    request = OrderCreate(
        customer_id=conversation.customer_id,
        conversation_id=conversation.id,
        channel="WEB",
        items=[
            OrderItemCreate(product_id=item.product_id, quantity=item.quantity)
            for item in sorted(action.items, key=lambda item: item.product_id)
        ],
    )
    savepoint = await session.begin_nested()
    try:
        order = await OrderService.create_order(session, DEMO_ORGANIZATION_ID, request)
        return DemoReceipt(
            currency=order.currency,
            total=order.total_amount,
            items=[
                ReceiptItem(
                    title=item.product_title,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    total=item.total_price,
                )
                for item in order.items
            ],
        )
    finally:
        await savepoint.rollback()


async def run_turn(
    session: AsyncSession, conversation: Conversation, turn: DemoTurn, settings: Settings
) -> DemoSession:
    history = await read_messages(session, conversation)
    if any(
        (msg.raw_payload or {}).get("demo_request_id") == str(turn.request_id) for msg in history
    ):
        return session_view(conversation, history)
    if sum(msg.sender_type == MessageSenderType.CUSTOMER for msg in history) >= MAX_TURNS:
        raise AppException(429, "DEMO_TURN_LIMIT", "Start a new session to continue the demo.")
    if not conversation.is_ai_active and not isinstance(turn.action, ChatAction):
        raise ConflictException("Staff handoff is already active.", "DEMO_HANDOFF_ACTIVE")

    action = turn.action
    activity: list[str] = []
    receipt = None
    sender = MessageSenderType.SYSTEM
    if isinstance(action, ChatAction):
        customer_text = action.text
        reply = ""
        if conversation.is_ai_active:
            reply, activity = await agent_reply(session, conversation, history, action, settings)
            sender = MessageSenderType.AI_AGENT
    elif isinstance(action, CheckoutAction):
        customer_text = "Preview checkout"
        receipt = await preview_checkout(session, conversation, action)
        reply = "Your basket passed the stock check. Here’s your sample receipt."
        activity = ["Stock checked", "Total calculated"]
    else:
        customer_text = "Request a staff member"
        await ConversationService.update_takeover(
            session,
            DEMO_ORGANIZATION_ID,
            conversation.id,
            ConversationTakeoverUpdate(is_ai_active=False),
        )
        reply = "Staff handoff requested. The assistant is paused for this conversation."
        activity = ["Staff handoff"]

    inbound, _ = await MessageService.append_message(
        session,
        DEMO_ORGANIZATION_ID,
        conversation.id,
        MessageCreate(
            sender_type=MessageSenderType.CUSTOMER,
            direction=MessageDirection.INBOUND,
            text_body=customer_text,
            raw_payload={"demo_request_id": str(turn.request_id)},
        ),
    )
    history.append(inbound)
    if reply:
        outbound, _ = await MessageService.append_message(
            session,
            DEMO_ORGANIZATION_ID,
            conversation.id,
            MessageCreate(
                sender_type=sender,
                text_body=reply[:4096],
                raw_payload={
                    "demo_activity": activity,
                    "demo_receipt": receipt.model_dump(mode="json") if receipt else None,
                },
            ),
        )
        history.append(outbound)
    return session_view(conversation, history)
