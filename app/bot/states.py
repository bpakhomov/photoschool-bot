from __future__ import annotations

from maxapi.context import State, StatesGroup


class ApplicationForm(StatesGroup):
    branch = State()
    age_group = State()
    child_name = State()
    child_age = State()
    parent_name = State()
    parent_phone = State()
    trial_date = State()
    comment = State()
