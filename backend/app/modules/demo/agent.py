import json
import re
from collections.abc import Sequence
from decimal import Decimal
from typing import Any
from uuid import uuid4

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class GuidedStoreModel(BaseChatModel):
    """Give guided visitors a predictable tool-driven turn without provider credentials."""

    @property
    def _llm_type(self) -> str:
        return "guided-store-demo"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> BaseChatModel:
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        latest = messages[-1]
        if not isinstance(latest, ToolMessage):
            reply = AIMessage(
                content="",
                tool_calls=[{"name": "search_catalog", "args": {"query": ""}, "id": uuid4().hex}],
            )
        else:
            questions = [
                str(msg.content).lower() for msg in messages if isinstance(msg, HumanMessage)
            ]
            results = json.loads(str(latest.content)).get("results")
            reply = AIMessage(content=self._answer(questions, results))
        return ChatResult(generations=[ChatGeneration(message=reply)])

    @staticmethod
    def _answer(questions: list[str], products: list[dict[str, Any]] | None) -> str:
        if products is None:
            return "I couldn't read the sample catalog. Please try again."
        if not products:
            return "There are no products in the sample catalog right now."

        question = questions[-1]
        words = set(re.findall(r"[a-z]+", question))
        matching = [item for item in products if words.intersection(item["title"].lower().split())]
        if (
            not matching
            and len(questions) > 1
            and words.intersection({"it", "that", "one", "them"})
        ):
            previous = set(re.findall(r"[a-z]+", questions[-2]))
            matching = [
                item for item in products if previous.intersection(item["title"].lower().split())
            ]
        if words.intersection({"order", "buy", "checkout", "cart", "basket"}):
            return (
                "Add items from the catalog and select Preview checkout to check price and stock."
            )
        if words.intersection({"human", "staff", "person"}):
            return "Select Request staff in the inbox to try a handoff."
        if words.intersection({"cheapest", "affordable", "budget"}):
            available = [item for item in (matching or products) if item["in_stock"]]
            matching = sorted(available, key=lambda item: Decimal(item["price"]))[:1]
            if not matching:
                return "There are no matching items in stock."
        budget = re.search(r"(?:under|below|less than)\s*\$?\s*(\d+(?:\.\d{1,2})?)", question)
        if budget:
            matching = [
                item
                for item in (matching or products)
                if Decimal(item["price"]) < Decimal(budget[1])
            ]
            if not matching:
                return "There are no matching items below that price in the sample catalog."

        lines = []
        for item in matching or products:
            stock = f"{item['available_quantity']} in stock" if item["in_stock"] else "sold out"
            lines.append(f"{item['title']} — {item['currency']} {item['price']} · {stock}")
        return "I checked the Trail Supply catalog.\n\n" + "\n".join(lines)
