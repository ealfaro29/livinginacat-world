"""Learn the three fixed gestures of the compact native ProfileGram input sheet."""

from entity.common.bbox import center_of
from entity.entity.action_memory import (
    PROFILEGRAM_INPUT,
    action_context,
    forget_action,
    load_action,
    remember_action,
)


def load_profile_input(directory=None):
    return load_action(PROFILEGRAM_INPUT, directory)


def forget_profile_input(memory, directory=None):
    if memory.name != PROFILEGRAM_INPUT:
        return False
    return forget_action(memory, directory)


_STAGES = (
    ("empty", "field", "field_id"),
    ("menu", "paste", "control_id"),
    ("filled", "done", "control_id"),
)


class ProfileInputLearning:
    """Retain only controls corroborated on the same clean photo as the issued gesture."""

    def __init__(self, directory=None):
        self.directory = directory
        self.context = action_context(directory, name=PROFILEGRAM_INPUT)
        self.points = {}
        self.last_observed = 0

    def observe(self, stage, view, box, username):
        from entity.entity.instagram_navigation import (
            _compact_username_sheet,
            _native_prompt,
            _row,
        )
        from entity.entity.safari_navigation import recent

        if self.context is None or len(self.points) >= len(_STAGES):
            return
        expected, key, row_key = _STAGES[len(self.points)]
        if (
            stage != expected
            or view.source != "camera"
            or view.quality_warning is not None
            or not recent(view)
            or view.observed_after <= self.last_observed
        ):
            self.context = None
            return
        report = _native_prompt(view, stage, username)
        compact = _compact_username_sheet(view, stage, username)
        row = _row(view, report, row_key) if report and report == compact else None
        if not row or row.kind != "text" or tuple(box) != tuple(row.bbox):
            self.context = None
            return
        self.points[key] = center_of(row.bbox)
        self.last_observed = view.observed_after

    def finish(self, result, username):
        """Commit after the destination confirms the preceding three contacts."""
        from entity.entity.instagram_navigation import _native_profile
        from entity.entity.safari_navigation import camera_observation

        if self.context is None or len(self.points) != len(_STAGES):
            return None
        view = camera_observation(result)
        if not view or view.observed_after <= self.last_observed:
            return None
        if view.quality_warning is not None:
            from entity.entity.instagram_follow import verified_profile_observation

            if not verified_profile_observation(result, username):
                return None
        if not _native_profile(view, username):
            return None
        return remember_action(
            PROFILEGRAM_INPUT,
            self.points,
            self.directory,
            expected_context=self.context,
        )
