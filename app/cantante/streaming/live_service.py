"""Small Pipecat 1.11 adapter for explicit microphone closure and silent turns."""
from dataclasses import dataclass

from pipecat.frames.frames import DataFrame, LLMFullResponseEndFrame
from pipecat.processors.frame_processor import FrameDirection
from pipecat.services.google.gemini_live.llm import GeminiLiveLLMService


@dataclass
class AudioStreamEndFrame(DataFrame):
    """Ordered behind PCM; a SystemFrame could overtake the recorded audio."""


class CantanteLiveService(GeminiLiveLLMService):
    async def process_frame(self, frame, direction):
        if isinstance(frame, AudioStreamEndFrame) and direction == FrameDirection.DOWNSTREAM:
            if self._session and self._ready_for_realtime_input:
                try:
                    # With automatic VAD, microphone pauses must flush cached audio.
                    await self._session.send_realtime_input(audio_stream_end=True)
                except Exception as exc:
                    await self._handle_send_error(exc)
            return
        await super().process_frame(frame, direction)

    async def _handle_msg_turn_complete(self, message):
        was_responding = self._bot_is_responding
        await super()._handle_msg_turn_complete(message)
        # Pipecat emits End only for a bot that produced output. A confirmed
        # silent completion is still terminal for our manually queued input.
        if not was_responding:
            await self.push_frame(LLMFullResponseEndFrame())
