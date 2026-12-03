"""Attach the camera frames a running tool uses to its operator history."""

import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from contextvars import ContextVar

from entity.core.vision.preprocess import rectify_camera_screen, resize_to_max_edge
from entity.core.vision.util import decode_image, encode_jpeg
from entity.entity.camera_feed import MAX_JPEG_BYTES

log = logging.getLogger(__name__)
_observer: ContextVar["_ActionImages | None"] = ContextVar("entity_camera_observer", default=None)
# Only explicit tool observations reach the writer. Queue compact JPEGs, never
# sensor buffers, and serialize database writes independently of rig motion.
_writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="entity-camera-feed")


def feed_call(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except Exception as exc:
        log.warning(
            "Camera feed %s unavailable (%s)", operation.__name__, type(exc).__name__
        )
        return None


def observe(sample, *, render=None):
    """Publish only while a task owns this tool; asyncio.to_thread copies its context."""
    observer = _observer.get()
    if observer is not None and sample is not None:
        feed_call(observer.acquired, sample, render)


def optical_view(frame):
    """Display the glass from this acquisition when the tool worked on a legacy crop."""
    observer = _observer.get()
    if observer is not None and observer.latest is not None and observer.latest.frame is frame:
        return observer.display()
    return frame


def observe_returned_view(jpeg, captured_at=None):
    """Prefer the tool's annotated view when it uses the same acquisition."""
    observer = _observer.get()
    if observer is not None:
        feed_call(observer.returned, jpeg, captured_at)


def _jpeg(frame):
    return encode_jpeg(resize_to_max_edge(frame, 900), quality=76)


class _ActionImages:
    """Hold one acquisition until the tool annotates it or takes its next photo."""

    def __init__(self, feed, entry):
        self.feed = feed
        self.entry = entry
        self.latest = None
        self.render = None
        self.write = None

    def _submit(self, jpeg, captured_at):
        self.write = _writer.submit(
            feed_call, self.feed.set_image, self.entry, jpeg, captured_at=captured_at
        )

    def acquired(self, sample, render):
        if self.latest is not None and self.latest.published_at != sample.published_at:
            self.flush()
        self.latest = sample
        self.render = render

    def display(self):
        frame = self.latest.frame
        return self.render(frame) if self.render is not None else frame

    def returned(self, jpeg, captured_at):
        if self.latest is not None:
            if captured_at is None or self.latest.published_at == captured_at:
                if self.render is not None:
                    # Keep the clean glass image from the identical camera acquisition.
                    self.flush()
                    return
                captured_at = self.latest.published_at
                self.latest = None
            else:
                self.flush()
        if len(jpeg) > MAX_JPEG_BYTES:
            jpeg = _jpeg(decode_image(jpeg))
        self._submit(jpeg, captured_at if captured_at is not None else time.time())

    def flush(self):
        if self.latest is not None:
            self._submit(_jpeg(self.display()), self.latest.published_at)
            self.latest = None
            self.render = None


@asynccontextmanager
async def recording_action(feed, task, action):
    entry = feed_call(feed.start_action, task["title"], action, task_id=task["id"])
    images = _ActionImages(feed, entry) if entry else None
    token = _observer.set(images)
    try:
        yield
    finally:
        _observer.reset(token)
        if images is not None:
            ended_at = time.time()
            feed_call(images.flush)
            if images.write is not None:
                await asyncio.wrap_future(images.write)
            feed_call(feed.finish_action, entry, ended_at=ended_at)


def save_idle_image(feed, entry, rig):
    """Borrow the latest published pixels. This path never opens or parks hardware."""
    camera = rig.cam
    if camera is None or not rig.ready:
        return False
    sample = camera.published_preview()
    if sample is None or camera is not rig.cam:
        return False
    frame = sample.frame
    if rig.transforms is not None:
        frame = rectify_camera_screen(frame, rig.transforms, rig.calibration, max_long_edge=900)
    return feed.set_image(entry, _jpeg(frame), captured_at=sample.published_at)
