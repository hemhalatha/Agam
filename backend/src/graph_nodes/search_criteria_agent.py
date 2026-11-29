from typing import Dict, Any
from langchain_core.messages import AIMessage, ToolMessage
from dotenv import load_dotenv
import json
from pathlib import Path
from langchain_core.pydantic_v1 import BaseModel
from src.util.property_search import PropertySearchUnavailable, search_properties
from src.util.state import State
from src.util.llm import (
    create_chat_model,
    create_fallback_chat_model,
    with_provider_fallback,
)
from src.util.timing import timed_step

load_dotenv()

model = create_chat_model()
fallback_model = create_fallback_chat_model()

class SearchCriteriaObject(BaseModel):
    city: str | None = None
    state: str | None = None
    min_bedroom: int | None = None
    min_bathroom: int | None = None
    max_price: float | None = None
    min_price: float | None = None

# Use function calling so both providers use the same structured-output path.
structured_llm = with_provider_fallback(
    model.with_structured_output(SearchCriteriaObject, method="function_calling"),
    fallback_model.with_structured_output(
        SearchCriteriaObject, method="function_calling"
    )
    if fallback_model
    else None,
    "search_criteria",
)

SYSTEM_MESSAGE = Path(__file__).with_name("search_agent.md").read_text(encoding="utf-8")

def search_criteria_agent(state: State, config=None) -> Dict[str, Any]:
    last_tool_call = state["messages"][-1].tool_calls[0]
    tool_call_id = last_tool_call["id"]
    user_query = last_tool_call["args"]["request"]

    current_criteria = state.get("search_criteria", {})
    messages = [
        {
            "role": "system",
            "content": SYSTEM_MESSAGE + "\nReturn only the criteria JSON object.",
        },
        {"role": "user", "content": f"Current Criteria: {json.dumps(current_criteria, indent=2)}"},
        {"role": "user", "content": f"User Query: {user_query}"},
    ]

    try:
        with timed_step("model.search_criteria", config):
            response = structured_llm.invoke(messages, config=config)
        new_search_criteria = response.dict(exclude_none=True)
    except Exception:
        return {
            "search_criteria": current_criteria,
            "messages": [
                ToolMessage(content="Search criteria were not updated.", tool_call_id=tool_call_id),
                AIMessage(
                    content="I couldn't update your search preferences. Please try again."
                ),
            ],
        }

    preferences = ", ".join(
        f"{key.replace('_', ' ')}: {value}"
        for key, value in new_search_criteria.items()
    )
    try:
        with timed_step("tavily.search", config):
            results = search_properties(user_query, new_search_criteria)
    except (PropertySearchUnavailable, ValueError):
        results = []

    response_message = ""
    if preferences:
        response_message = f"I’ve noted your preferences: {preferences}. "

    if results:
        response_message += (
            f"\n\nI found {len(results)} possible listings ({results[0]['retrieved_at']}). Please verify prices and availability on each source.\n\n"
            "| Property | Summary | Listing |\n"
            "| --- | --- | --- |"
        )
        for result in results:
            title = result["title"].replace("|", "\\|").replace("\n", " ")
            summary = result["content"].replace("|", "\\|").replace("\n", " ")
            response_message += (
                f"\n| {title} | {summary} | [View listing]({result['url']}) |"
            )
    else:
        response_message += (
            "I couldn’t retrieve property listings just now. You can still refine "
            "your preferences, and I can search again when browsing is available."
        )

    return {
        "search_criteria": new_search_criteria,
        "property_results": [
            {
                "title": result["title"],
                "url": result["url"],
                "summary": result["content"],
                "retrieved_at": result["retrieved_at"],
            }
            for result in results
        ],
        "messages": [
            ToolMessage(content="Search criteria processed.", tool_call_id=tool_call_id),
            AIMessage(content=response_message),
        ],
    }
