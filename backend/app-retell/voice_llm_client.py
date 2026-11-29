from typing import List

from .custom_types import ResponseResponse, Utterance

begin_sentence = "Hey there, I'm an AI real estate assistant. How can I help you?"


class VoiceLlmClient:
    def draft_begin_message(self) -> ResponseResponse:
        return ResponseResponse(
            response_id=0,
            content=begin_sentence,
            content_complete=True,
            end_call=False,
        )

    def convert_transcript_to_message(self, transcript: List[Utterance]) -> str:
        messages = []
        for utterance in transcript:
            role = "assistant" if utterance.role == "agent" else "user"
            messages.append({"role": role, "content": utterance.content})
        return messages[-1]["content"]
