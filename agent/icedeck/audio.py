"""Speaker volume, speaker mute and microphone mute.

Every COM call happens on one dedicated thread. That thread polls the state twice a
second and publishes a snapshot that the rest of the agent reads without locking.
"""

import logging
import queue
import threading
from concurrent.futures import Future
from dataclasses import dataclass, replace

from . import env
from .errors import ActionError, unavailable

log = logging.getLogger(__name__)
POLL_SECONDS = 0.5


@dataclass(frozen=True)
class AudioState:
    volume: int | None = None  # None: no speaker device
    muted: bool = False
    mic: bool | None = None  # microphone muted; None: no microphone


class ComAudio:
    """The real endpoints. Create and use on the audio thread only."""

    def __init__(self):
        from comtypes import CLSCTX_ALL, CLSCTX_INPROC_SERVER, CoCreateInstance
        from pycaw.api.endpointvolume import IAudioEndpointVolume
        from pycaw.api.mmdeviceapi import IMMDeviceEnumerator
        from pycaw.constants import CLSID_MMDeviceEnumerator

        self._iface = IAudioEndpointVolume
        self._context = CLSCTX_ALL
        self._enumerator = CoCreateInstance(CLSID_MMDeviceEnumerator, IMMDeviceEnumerator, CLSCTX_INPROC_SERVER)
        self._cache: dict[int, tuple[str, object]] = {}

    def _endpoint(self, flow: int):
        """IAudioEndpointVolume of the current default device (0 speakers, 1 microphone), or None."""
        try:
            device = self._enumerator.GetDefaultAudioEndpoint(flow, 1)
            ident = device.GetId()
            cached = self._cache.get(flow)
            if cached and cached[0] == ident:
                return cached[1]
            volume = device.Activate(self._iface._iid_, self._context, None).QueryInterface(self._iface)
            self._cache[flow] = (ident, volume)
            return volume
        except Exception:
            self._cache.pop(flow, None)
            return None

    def read(self) -> AudioState:
        state = AudioState()
        try:
            speaker = self._endpoint(0)
            if speaker is not None:
                state = AudioState(round(speaker.GetMasterVolumeLevelScalar() * 100), bool(speaker.GetMute()))
        except Exception:
            self._cache.pop(0, None)
        try:
            mic = self._endpoint(1)
            if mic is not None:
                state = replace(state, mic=bool(mic.GetMute()))
        except Exception:
            self._cache.pop(1, None)
        return state

    def set_volume(self, level: int) -> None:
        self._endpoint(0).SetMasterVolumeLevelScalar(level / 100, None)

    def set_muted(self, on: bool) -> None:
        self._endpoint(0).SetMute(int(on), None)

    def set_mic(self, on: bool) -> None:
        self._endpoint(1).SetMute(int(on), None)


class MemoryAudio:
    """Dry-run stand-in, seeded from the real values."""

    def __init__(self, seed: AudioState):
        self._state = seed

    def read(self) -> AudioState:
        return self._state

    def set_volume(self, level: int) -> None:
        self._state = replace(self._state, volume=level)

    def set_muted(self, on: bool) -> None:
        self._state = replace(self._state, muted=on)

    def set_mic(self, on: bool) -> None:
        self._state = replace(self._state, mic=on)


class AudioService:
    def __init__(self, backend_factory=ComAudio):
        self._factory = backend_factory
        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self.state = AudioState()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._main, name="icedeck-audio", daemon=True)
        self._thread.start()

    def wait_ready(self, timeout: float = 5.0) -> None:
        self._ready.wait(timeout)

    def stop(self) -> None:
        if self._thread:
            self._jobs.put(None)
            self._thread.join(2)

    def _main(self) -> None:
        initialised = False
        try:
            # comtypes initialises COM on the thread that first imports it, so import it here.
            import comtypes

            comtypes.CoInitialize()
            initialised = True
        except Exception as exc:
            log.error("COM is not available: %s", exc)
        backend = None
        try:
            backend = self._open()
            self._loop(backend)
        finally:
            backend = None  # release the COM objects before leaving the apartment
            if initialised:
                comtypes.CoUninitialize()

    def _open(self):
        try:
            backend = self._factory()
            self.state = backend.read()
        except Exception as exc:
            log.error("audio control is not available: %s", exc)
            backend = MemoryAudio(AudioState())
        if env.dry_run():
            backend = MemoryAudio(self.state)
        self._ready.set()
        return backend

    def _loop(self, backend) -> None:
        while True:
            job = None
            try:
                job = self._jobs.get(timeout=POLL_SECONDS)
                if job is None:
                    return
            except queue.Empty:
                pass
            if job:
                future, work = job
                try:
                    work(backend, backend.read())
                    self.state = backend.read()
                    future.set_result(None)
                except ActionError as exc:
                    future.set_exception(exc)
                except Exception as exc:
                    log.error("audio action failed: %s", exc)
                    future.set_exception(ActionError("failed", "Windows did not accept the audio change"))
            else:
                try:
                    self.state = backend.read()
                except Exception as exc:
                    log.debug("audio poll failed: %s", exc)

    def _submit(self, work) -> Future:
        future: Future = Future()
        if not self._thread or not self._thread.is_alive():
            future.set_exception(unavailable("Audio control is not available"))
        else:
            self._jobs.put((future, work))
        return future

    # -- actions; each returns a Future that ends when `state` is up to date --

    @staticmethod
    def _need_speaker(state: AudioState) -> None:
        if state.volume is None:
            raise unavailable("No speaker device was found")

    def set_volume(self, level: int) -> Future:
        def work(backend, state):
            self._need_speaker(state)
            backend.set_volume(level)
        return self._submit(work)

    def step_volume(self, delta: int) -> Future:
        def work(backend, state):
            self._need_speaker(state)
            backend.set_volume(max(0, min(100, state.volume + delta)))
        return self._submit(work)

    def mute(self, on: bool | None) -> Future:
        def work(backend, state):
            self._need_speaker(state)
            backend.set_muted(not state.muted if on is None else on)
        return self._submit(work)

    def mute_mic(self, on: bool | None) -> Future:
        def work(backend, state):
            if state.mic is None:
                raise unavailable("No microphone was found")
            backend.set_mic(not state.mic if on is None else on)
        return self._submit(work)
