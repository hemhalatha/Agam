from typing import Annotated, Optional, Callable, Dict, Any
from typing_extensions import NotRequired, TypedDict
from langgraph.graph.message import AnyMessage, add_messages
from langchain_core.messages import ToolMessage


# Define the SearchCriteria schema
class SearchCriteria(TypedDict):
    city: Optional[str]
    state: Optional[str]
    locality: Optional[str]
    localities: Optional[list[str]]
    location_relation: Optional[str]
    transaction_type: Optional[str]
    min_bedroom: Optional[int]
    max_bedroom: Optional[int]
    min_bathroom: Optional[int]
    max_price: Optional[float]
    min_price: Optional[float]


def update_search_criteria(
    current: SearchCriteria, new: SearchCriteria
) -> SearchCriteria:
    result = current.copy()
    
    city_in_new = "city" in new
    state_in_new = "state" in new
    location_changed = (
        city_in_new and new["city"] != current.get("city")
    ) or (state_in_new and new["state"] != current.get("state"))

    if city_in_new and state_in_new:
        result["city"] = new["city"]
        result["state"] = new["state"]
    # if only "city" in new criteria, remove the previous "state" in criteria
    # to avoid errors such as - city: Chicago, state: New York
    # where previous criteria had - city: New York, state: New York
    # and new criteria had - city: Chiaco, but no state
    elif city_in_new:
        result["city"] = new["city"]
        result.pop("state", None)
    elif state_in_new:
        result["state"] = new["state"]
        result.pop("city", None)

    if "localities" in new:
        result["localities"] = new["localities"]
        if new["localities"]:
            result["locality"] = new.get("locality") or new["localities"][0]
        else:
            result.pop("locality", None)
    elif "locality" in new:
        result["locality"] = new["locality"]
        result["localities"] = [new["locality"]] if new["locality"] else []
    if "location_relation" in new:
        result["location_relation"] = new["location_relation"]
    elif location_changed:
        if "locality" not in new and "localities" not in new:
            result.pop("locality", None)
            result.pop("localities", None)
        result.pop("location_relation", None)
    
    # Merge the remaining criteria
    for key in [
        "min_bedroom",
        "max_bedroom",
        "min_bathroom",
        "max_price",
        "min_price",
        "location_relation",
        "transaction_type",
    ]:
        if key in new:
            result[key] = new[key]
    
    return result


# Define the State schema
class State(TypedDict):
    search_criteria: Annotated[SearchCriteria, update_search_criteria]
    messages: Annotated[list[AnyMessage], add_messages]
    property_results: NotRequired[list[Dict[str, Any]]]

