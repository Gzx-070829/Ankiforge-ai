"""Content checks for closing the workbench. No files, settings or API keys."""

from __future__ import annotations

from ..agent.workbench import local_task_id


def input_key(source, goal, deck, model, reverse, budget, intent):
    return local_task_id(dict(source=source, goal=goal, deck=deck, model=model,
                              reverse=reverse, budget=budget, intent=intent))


def candidate_key(front, back, excerpt, decision, image):
    return local_task_id(dict(front=front, back=back, excerpt=excerpt,
                              decision=decision, image=image))


class WorkbenchDrafts:
    """Remember only the last acknowledged fingerprints, scoped to this window."""

    def __init__(self, initial):
        self.initial = initial
        self.inputs = initial
        self.saved = {}

    def on_saved(self, inputs, submitted):
        # Save only the batch submitted. A later edit during the asynchronous
        # operation, another batch, or a skipped candidate is not covered.
        frozen = dict(submitted)

        def acknowledge():
            if inputs is not None:
                self.inputs = inputs
            self.saved.update(frozen)

        return acknowledge

    def unsaved(self, inputs, visible):
        if not visible and inputs == self.initial:
            return False
        return inputs != self.inputs or any(
            self.saved.get(key) != value for key, value in visible.items()
        )
