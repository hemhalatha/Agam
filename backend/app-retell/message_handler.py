import asyncio
import json
import logging
from datetime import datetime
from typing import List

from langchain_core.messages import HumanMessage, ToolMessage

from src.util.appointment_tools import sensitive_tool_names
from src.util.timing import attach_request_id, timed_step

from .adapters import MessageAdapter
from .custom_types import Utterance

logger = logging.getLogger(__name__)


async def process_message(
    receiver: MessageAdapter, sender: MessageAdapter, graph, config, data
):
    """Run one incoming message and log timings without logging message content."""
    config, request_id = attach_request_id(config)
    logger.info("PERF | request=%s | event=message_received", request_id)
    if not isinstance(data, dict) or "content" not in data:
        logger.warning("PERF | request=%s | event=message_ignored | reason=missing_content", request_id)
        return

    user_message = HumanMessage(content=data["content"])
    last_event = None
    final_content = ""
    property_results = []

    with timed_step("graph.execution", config):
        for event in graph.stream(
            {"messages": [user_message], "property_results": []},
            config,
            stream_mode="values",
        ):
            property_results = event.get("property_results", property_results)
            if "messages" in event and event["messages"]:
                last_event = event["messages"][-1]
                if last_event.content:
                    final_content = last_event.content

    if final_content:
        await send_response(sender, final_content, config, property_results)

    if last_event:
        response = await handle_event(last_event, sender, graph, config)
        if response:
            await send_response(sender, response, config)


async def handle_event(last_event, sender, graph, config):
    """Handle approval-required tool calls without logging arguments or content."""
    tool_calls = last_event.additional_kwargs.get("tool_calls")
    if tool_calls and tool_calls[-1]["function"]["name"] in sensitive_tool_names:
        return await handle_sensitive_tool_call(
            sender, graph, tool_calls[-1]["id"], config
        )
    return None


async def handle_sensitive_tool_call(sender, graph, tool_call_id, config):
    """Pause for approval, then resume or reject the sensitive operation."""
    logger.info(
        "PERF | request=%s | event=approval_required",
        config.get("configurable", {}).get("request_id", "unknown"),
    )
    await send_response(
        sender, "Confirmation Required, to confirm please reply with 'yes'", config
    )

    approval_data = await receive_message(sender, config=config)
    if not approval_data:
        return "User did not respond in time."

    user_approval = approval_data.get("content", "").strip().lower()
    if user_approval == "yes":
        final_content = ""
        with timed_step("graph.resume_after_approval", config):
            for event in graph.stream(None, config, stream_mode="values"):
                if "messages" in event and event["messages"]:
                    message = event["messages"][-1]
                    if message.content:
                        final_content = message.content
        if final_content:
            await send_response(sender, final_content, config)
        return None

    prompt = (
        "Action not approved. Please suggest alternatives or ask if there's "
        "anything else you can help with."
    )
    final_content = ""
    with timed_step("graph.resume_after_rejection", config):
        for event in graph.stream(
            {"messages": [ToolMessage(content=prompt, tool_call_id=tool_call_id)]},
            config,
            stream_mode="values",
        ):
            if "messages" in event and event["messages"]:
                message = event["messages"][-1]
                if message.content:
                    final_content = message.content

    if final_content:
        await send_response(sender, final_content, config)
    return None


async def receive_message(receiver: MessageAdapter, timeout=3600, config=None):
    """Receive a reply, reporting wait duration without logging its content."""
    try:
        with timed_step("approval.wait", config):
            raw_data = await asyncio.wait_for(receiver.receive_text(), timeout)
        return json.loads(raw_data)
    except asyncio.TimeoutError:
        logger.warning("Approval response timed out.")
        return None
    except json.JSONDecodeError:
        logger.warning("Approval response was not valid JSON.")
        return None


async def send_response(sender: MessageAdapter, response, config, property_results=None):
    """Send one response and log the delivery time, not the response content."""
    response_payload = {
        "type": "bot_response",
        "content": response,
        "timestamp": datetime.now().isoformat(),
    }
    if property_results:
        response_payload["properties"] = property_results
    configurable = config.get("configurable", {})
    if "response_id" in configurable:
        response_payload["response_id"] = configurable["response_id"]
    with timed_step("response.send", config):
        await sender.send_json(response_payload)


def convert_transcript_to_message(self, transcript: List[Utterance]):
    messages = []
    for utterance in transcript:
        if utterance.role == "agent":
            messages.append({"role": "assistant", "content": utterance.content})
        else:
            messages.append({"role": "user", "content": utterance.content})
    return messages
