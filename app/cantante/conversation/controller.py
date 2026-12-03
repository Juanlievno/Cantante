"""Sequential push-to-talk pipeline with interrupt-safe late-result handling."""

from __future__ import annotations

from dataclasses import dataclass
from collections import deque
from pathlib import Path
from queue import Empty, Queue
import sys
import tempfile
from threading import Thread
from typing import Any, Callable, Sequence

from cantante.errors import (
    AudioBusyError,
    ComponentMissingError,
    ComponentUnavailableError,
    UnsupportedAudioError,
)
from cantante.audio.envelope import normalize_speech_envelope
from cantante.face.animator import FaceAnimator, RuntimeState
from cantante.face.renderer import FaceState
from cantante.llm.client import Turn
from cantante.conversation.show_instructions import is_wait_reply


@dataclass(frozen=True)
class ConversationSnapshot:
    state: RuntimeState
    face: FaceState
    status: str
    error: str | None
    audio_level: float = 0.0


class ConversationController:
    _UNCLEAR_REPLY = "No te entendí bien. ¿Me lo repites?"
    """Coordinate external components without running UI work on the worker."""

    _STOP = object()
    _COMPONENT_ERRORS = (
        AudioBusyError,
        ComponentMissingError,
        ComponentUnavailableError,
        UnsupportedAudioError,
        OSError,
        ValueError,
    )

    def __init__(
        self,
        *,
        capture: Any,
        stt: Any,
        llama_server: Any,
        llama_client: Any,
        tts: Any,
        playback: Any,
        envelope: Callable[[Path], list[float]],
        animator: FaceAnimator,
        work_root: Path | None = None,
        text_observer: Callable[[str], Any] | None = None,
        answer_filter: Callable[[str], str] | None = None,
        voice_client: Any = None,
    ) -> None:
        self._capture = capture
        self._stt = stt
        self._llama_server = llama_server
        self._llama_client = llama_client
        self._tts = tts
        self._playback = playback
        self._envelope = envelope
        self._animator = animator
        self._text_observer = text_observer
        self._answer_filter = answer_filter
        self._voice_client = voice_client
        if work_root is not None:
            work_root.mkdir(parents=True, exist_ok=True)
        # Separate sessions cannot overwrite audio still being produced by a
        # cancelled worker. Recordings are removed once that worker has exited.
        self._temporary = tempfile.TemporaryDirectory(prefix="session-", dir=work_root)
        self._work_root = Path(self._temporary.name)

        self._jobs: Queue[Any] = Queue()
        self._events: Queue[tuple[Any, ...]] = Queue()
        self._state = RuntimeState.IDLE
        self._generation = 0
        self._history: list[Turn] = []
        self._audio_levels: list[float] = []
        self._error: str | None = None
        self._server_starting = llama_server is not None
        self._defer_events_once = False
        self._closed = False
        self._recording = False
        self._capture_serial = 0
        self._pending = deque()
        self._waiting_for_cue = False
        self._active_source = None
        self._failed_source = None
        self._failed_ready = None
        self._phase = ''
        self.last_user = ""
        self.last_answer = ""
        self._worker = Thread(target=self._work, name="cantante-conversation", daemon=True)
        self._worker.start()

    @property
    def state(self) -> RuntimeState:
        return self._state

    @property
    def generation(self) -> int:
        return self._generation

    @property
    def has_failed_turn(self):
        return self._failed_source is not None

    def retry_failed(self):
        if self._closed or not self.has_failed_turn:
            return
        if self._recording:
            raise ValueError('Suelta Hablar antes de reintentar la intervención.')
        source, ready = self._failed_source, self._failed_ready
        self._failed_source = self._failed_ready = None
        self._error = None
        self._phase = ''
        if ready is not None:
            # Output device failure: reuse the received reply, no paid request.
            self._active_source = source
            self._generation += 1
            self._state = RuntimeState.THINKING
            self._events.put((self._generation, 'ready', *ready))
        else:
            self._pending.appendleft(source)
            self._start_next()

    def discard_failed(self):
        if self._closed or not self.has_failed_turn:
            return
        self._failed_source = self._failed_ready = None
        self._active_source = None
        self._error = None
        self._phase = ''
        self._start_next()

    def cancel_listening(self) -> None:
        """Cancel an incomplete PTT capture and discard it."""
        if self._recording:
            try:
                self._capture.stop()
            except self._COMPONENT_ERRORS:
                pass
        self._recording = False
        if self._state is RuntimeState.LISTENING:
            self._state = RuntimeState.IDLE

    def cancel_pending(self) -> None:
        """Invalidate late STT/LLM/TTS events without stopping current speech."""
        self._pending.clear()
        if self._state is RuntimeState.SPEAKING:
            return
        self._generation += 1
        self._audio_levels = []
        self._state = RuntimeState.LISTENING if self._recording else RuntimeState.IDLE

    def press(self) -> None:
        if self._closed or self._recording:
            return
        if self.has_failed_turn:
            raise ValueError('La cola está pausada. Reintenta o descarta la intervención fallida.')
        if len(self._pending) >= 3:
            raise ValueError('Hay 3 intervenciones pendientes. Espera o pulsa Interrumpir para descartarlas.')
        self._capture_serial += 1
        self._error = None
        try:
            self._capture.start(self._work_root / f"capture-{self._capture_serial}.wav")
        except self._COMPONENT_ERRORS as error:
            self._error = str(error)
            return
        self._recording = True
        if self._state is RuntimeState.IDLE:
            self._state = RuntimeState.LISTENING

    def release(self) -> None:
        if self._closed or not self._recording:
            return
        self._recording = False
        try:
            capture_path = self._capture.stop()
        except self._COMPONENT_ERRORS as error:
            self._error = str(error)
            if self._state is RuntimeState.LISTENING:
                self._state = RuntimeState.IDLE
            return
        if self._state is RuntimeState.LISTENING:
            self._state = RuntimeState.IDLE
        self._pending.append(capture_path)
        self._start_next()

    def submit_text(self, text: str) -> None:
        text = text.strip()
        if not text or self._closed:
            return
        if self.has_failed_turn:
            raise ValueError('La cola está pausada. Reintenta o descarta la intervención fallida.')
        if len(self._pending) + int(self._recording) >= 3:
            raise ValueError('Hay 3 intervenciones pendientes. Espera o pulsa Interrumpir para descartarlas.')
        self._error = None
        self._pending.append(text)
        self._start_next()

    def _start_next(self):
        if self._closed or self.has_failed_turn or self._recording or self._state is not RuntimeState.IDLE or not self._pending:
            return
        source = self._pending.popleft()
        self._active_source = source
        self._phase = ''
        self._generation += 1
        self._state = RuntimeState.THINKING if isinstance(source, str) else RuntimeState.TRANSCRIBING
        self._defer_events_once = True
        self._jobs.put((self._generation, source, tuple(self._history)))

    def interrupt(self) -> None:
        self.cancel_listening()
        self._generation += 1
        self._pending.clear()
        self._waiting_for_cue = False
        self._active_source = self._failed_source = self._failed_ready = None
        self._phase = ''
        self._playback.stop()
        self._audio_levels = []
        self._state = RuntimeState.IDLE
        self._error = None

    def set_face_override(self, state: FaceState, until_ms: int) -> None:
        self._animator.set_override(state, until_ms)

    def clear_face_override(self) -> None:
        self._animator.clear_override()

    def set_eyes_override(self, name: str) -> None:
        self._animator.set_eyes_override(name)

    def clear_eyes_override(self) -> None:
        self._animator.clear_eyes_override()

    def set_mouth_override(self, name: str) -> None:
        self._animator.set_mouth_override(name)

    def clear_mouth_override(self) -> None:
        self._animator.clear_mouth_override()

    def tick(self, now_ms: int) -> ConversationSnapshot:
        if self._defer_events_once:
            self._defer_events_once = False
        else:
            self._consume_one_event()

        audio_level = 0.0
        if self._state is RuntimeState.SPEAKING:
            if not self._playback.is_playing():
                self._state = RuntimeState.LISTENING if self._recording else RuntimeState.IDLE
                self._audio_levels = []
            elif self._audio_levels:
                index = min(
                    self._playback.position_ms() // 40,
                    len(self._audio_levels) - 1,
                )
                audio_level = self._audio_levels[index]

        self._start_next()
        error = self._error
        status = {
            RuntimeState.IDLE: "LISTO",
            RuntimeState.LISTENING: "ESCUCHANDO",
            RuntimeState.TRANSCRIBING: "TRANSCRIBIENDO",
            RuntimeState.THINKING: "PENSANDO",
            RuntimeState.SPEAKING: "HABLANDO",
        }[self._state]
        if self._phase and self._state in (RuntimeState.THINKING, RuntimeState.TRANSCRIBING):
            status = self._phase.upper()
        if self._state is RuntimeState.IDLE and self._waiting_for_cue:
            status = 'ESPERANDO SEÑAL'
        if self.has_failed_turn:
            status = 'COLA PAUSADA · REINTENTAR O DESCARTAR'
        if self._recording:
            status += ' · GRABANDO'
        if self._pending:
            status += f' · {len(self._pending)} INTERVENCIÓN(ES) PENDIENTE(S)'
        if self._server_starting and self._state is RuntimeState.IDLE and error is None:
            status = "CONECTANDO IA"
        return ConversationSnapshot(
            state=self._state,
            face=self._animator.update(now_ms, self._state, audio_level),
            status=status,
            error=error,
            audio_level=audio_level,
        )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._recording:
            try:
                self._capture.stop()
            except self._COMPONENT_ERRORS as error:
                self._error = str(error)
        self._recording = False
        self._pending.clear()
        self._playback.stop()
        self._jobs.put(self._STOP)
        self._worker.join(timeout=5.0)
        if self._worker.is_alive():
            self._error_once = "conversation worker did not stop"
        if self._llama_server is not None:
            self._llama_server.stop()
        self._state = RuntimeState.IDLE
        if not self._worker.is_alive():
            self._temporary.cleanup()

    def _consume_one_event(self) -> None:
        try:
            event = self._events.get_nowait()
        except Empty:
            return
        generation, kind, *payload = event
        if kind == "server-ready":
            self._server_starting = False
            return
        if kind == "server-error":
            self._server_starting = False
            self._set_error(payload[0])
            return
        if generation != self._generation:
            return
        if kind == 'progress':
            self._phase = payload[0]
        elif kind == "transcribed":
            text = payload[0]
            self.last_user = text
            # Even an empty transcription is followed by the clarification voice.
            # Keep SHOW paused until that voice has completed or failed.
            self._state = RuntimeState.THINKING
        elif kind == "ready":
            user_text, answer, speech_path, levels = payload
            self._failed_ready = tuple(payload)
            waiting = is_wait_reply(answer)
            self.last_answer = '' if waiting else answer
            if not waiting:
                try:
                    self._playback.start(speech_path)
                except self._COMPONENT_ERRORS as error:
                    self._set_error(error)
                    return
            if user_text:
                self._history.extend((Turn("user", user_text), Turn("assistant", answer)))
                self._history = self._history[-12:] if self._voice_client else self._history[-4:]
            self._audio_levels = normalize_speech_envelope(levels)
            self._waiting_for_cue = waiting
            self._active_source = self._failed_ready = None
            self._phase = ''
            self._state = (RuntimeState.LISTENING if self._recording else RuntimeState.IDLE) if waiting else RuntimeState.SPEAKING
        elif kind == "error":
            self._set_error(payload[0])

    def _work(self) -> None:
        if self._llama_server is not None:
            try:
                self._llama_server.start()
            except self._COMPONENT_ERRORS as error:
                self._events.put((-1, "server-error", error))
            else:
                self._events.put((-1, "server-ready"))

        while True:
            job = self._jobs.get()
            if job is self._STOP:
                self._temporary.cleanup()
                return
            generation, capture_path, history = job
            if self._closed or generation != self._generation:
                continue
            try:
                if self._voice_client is not None:
                    speech_path = self._work_root / f"speech-{generation}.wav"
                    if hasattr(self._voice_client, 'progress'):
                        self._voice_client.progress = lambda phase, g=generation: self._events.put((g, 'progress', phase))
                    result = self._voice_client.respond(capture_path, history, speech_path,
                        cancelled=lambda: self._closed or generation != self._generation)
                    if self._closed or generation != self._generation:
                        continue
                    self._events.put((generation, "transcribed", result.user_text))
                    levels = [] if is_wait_reply(result.text) else self._envelope(speech_path)
                    self._events.put((generation, "ready", result.user_text, result.text, speech_path, levels))
                    continue
                text = capture_path if isinstance(capture_path, str) else self._stt.transcribe(capture_path).strip()
                if self._closed or generation != self._generation:
                    continue
                if text and self._text_observer is not None:self._text_observer(text)
                self._events.put((generation, "transcribed", text))
                if not text:
                    speech_path = self._work_root / f"speech-{generation}.wav"
                    self._tts.synthesize(self._UNCLEAR_REPLY, speech_path)
                    levels = self._envelope(speech_path)
                    self._events.put(
                        (generation, "ready", "", self._UNCLEAR_REPLY, speech_path, levels)
                    )
                    continue
                if self._llama_server is not None:
                    self._llama_server.start()
                answer = self._llama_client.reply(text, history)
                if self._closed or generation != self._generation:
                    continue
                if is_wait_reply(answer):
                    self._events.put((generation, 'ready', text, answer, None, []))
                    continue
                if self._answer_filter is not None:answer=self._answer_filter(answer)
                if not answer:raise ValueError("LLM answer is empty after filtering")
                speech_path = self._work_root / f"speech-{generation}.wav"
                self._tts.synthesize(answer, speech_path)
                levels = self._envelope(speech_path)
                self._events.put(
                    (generation, "ready", text, answer, speech_path, levels)
                )
            except self._COMPONENT_ERRORS as error:
                self._events.put((generation, "error", error))

    def _set_error(self, error: BaseException) -> None:
        self._error = str(error)
        print(f"[Cantante] {type(error).__name__}: {self._error}", file=sys.stderr, flush=True)
        self._state = RuntimeState.LISTENING if self._recording else RuntimeState.IDLE
        if self._active_source is not None:
            self._failed_source = self._active_source
            self._active_source = None
