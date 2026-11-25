"""Provision the sample store via `python -m app.modules.demo.seed`."""

import asyncio
from argparse import ArgumentParser
from decimal import Decimal
from getpass import getpass
from uuid import UUID, uuid5

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.db import models as _models  # noqa: F401 - register ORM relationships for CLI
from app.db.session import async_session_factory, close_db_connection
from app.modules.auth.models import User
from app.modules.auth.schemas import RegisterRequest
from app.modules.organizations.models import MemberRole, Organization, OrganizationMember
from app.modules.products.models import Product

DEMO_ORGANIZATION_ID = UUID("a4b7e743-690e-46f1-b102-ccb8cf5de906")
DEMO_ORGANIZATION_NAME = "Trail Supply"

PRODUCTS = (
    ("PACK", "Ridge Daypack", "A light 18 L daypack with two bottle pockets.", "48.00", 9),
    ("FLASK", "Summit Flask", "An insulated 750 mL flask with a leakproof cap.", "28.00", 4),
    ("LANTERN", "Camp Lantern", "A rechargeable lantern with a warm low-light mode.", "36.00", 0),
)


async def seed_demo_store(session: AsyncSession) -> None:
    organization = await session.get(Organization, DEMO_ORGANIZATION_ID)
    if organization is None:
        session.add(
            Organization(
                id=DEMO_ORGANIZATION_ID,
                name=DEMO_ORGANIZATION_NAME,
                slug=f"trail-supply-demo-{DEMO_ORGANIZATION_ID.hex[:8]}",
            )
        )
        await session.flush()

    existing = await session.scalars(
        select(Product.sku).where(Product.organization_id == DEMO_ORGANIZATION_ID)
    )
    existing_skus = set(existing)
    for sku, title, description, price, stock in PRODUCTS:
        if sku not in existing_skus:
            session.add(
                Product(
                    id=uuid5(DEMO_ORGANIZATION_ID, sku),
                    organization_id=DEMO_ORGANIZATION_ID,
                    sku=sku,
                    title=title,
                    description=description,
                    price=Decimal(price),
                    currency="USD",
                    stock_quantity=stock,
                    is_active=True,
                )
            )
    await session.flush()


async def create_demo_staff(session: AsyncSession, request: RegisterRequest) -> None:
    email = request.email.lower()
    if await session.scalar(select(User.id).where(User.email == email)) is not None:
        raise SystemExit("Use a new email address for the dedicated demo staff account.")
    user = User(
        email=email,
        full_name=request.full_name,
        password_hash=await asyncio.to_thread(hash_password, request.password),
    )
    session.add(user)
    await session.flush()
    session.add(
        OrganizationMember(
            organization_id=DEMO_ORGANIZATION_ID, user_id=user.id, role=MemberRole.AGENT
        )
    )


async def main(staff: RegisterRequest | None) -> None:
    try:
        async with async_session_factory.begin() as session:
            await seed_demo_store(session)
            if staff is not None:
                await create_demo_staff(session, staff)
        print("Trail Supply sample store is ready.")
    finally:
        await close_db_connection()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--staff-email", help="Create a dedicated Trail Supply dashboard sign-in")
    args = parser.parse_args()
    staff_request = None
    if args.staff_email:
        password = getpass("Demo staff password (8–72 bytes): ")
        if len(password.encode()) > 72:
            raise SystemExit("Use a password of at most 72 bytes.")
        try:
            staff_request = RegisterRequest(
                email=args.staff_email,
                password=password,
                full_name="Trail Supply Staff",
                organization_name=DEMO_ORGANIZATION_NAME,
            )
        except ValidationError:
            raise SystemExit(
                "Enter a valid email and a password of at least 8 characters."
            ) from None
    asyncio.run(main(staff_request))
