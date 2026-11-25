# Browser chat demo

The reviewer opens `/demo` without signing in and chats with the sample Trail Supply shop. The browser calls a separate FastAPI demo API. Every database operation is scoped to a dedicated, explicitly seeded demo organization. The feature is enabled by deployment configuration.

- The chat runs through the existing LangGraph workflow and reads prices and inventory from the sample catalog. Guided mode requires no model credentials. A deployment can explicitly select the configured live model.
- The reviewer can compare products, check stock, and build a basket. Checkout runs the backend order validation and returns a receipt preview without committing an order or changing stock.
- Demo turns are recorded as `WEB` conversations. The reviewer can inspect their own transcript and tool activity in an inbox view, request a simulated staff handoff, or start a fresh conversation.
- Browser sessions use high-entropy capabilities. Turns are bounded and idempotent, and the demo never accepts a tenant ID, customer identity, price, or delivery details from a visitor.
- Acceptance covers the guided reply, checkout and rollback, handoff, tenant isolation, validation, and retry behavior. The public route must work independently of the merchant dashboard shell.
