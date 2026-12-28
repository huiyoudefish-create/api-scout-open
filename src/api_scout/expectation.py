"""S1-v1. In-memory review only. No transport, clock or imported project."""
from dataclasses import dataclass
from math import isfinite

ROUTE = "GET /demo/items"
SOURCES = ("UNKNOWN", "DOCUMENTED", "HUMAN_CONFIRMED", "CONFLICT")


@dataclass(frozen=True)
class Draft:
    exercise: str
    http_source: str = "UNKNOWN"
    data_source: str = "UNKNOWN"
    status: str = ""
    shape: str = ""

    def __post_init__(self):
        for value, options in zip(vars(self).values(), (
                ("A2", "A1"), SOURCES, SOURCES, ("", "200"), ("", "array", "object"))):
            if type(value) is not str or value not in options:
                raise ValueError

    @property
    def conflict(self):
        return self.shape == "object" or "CONFLICT" in (self.http_source, self.data_source)

    @property
    def ready(self):
        # A1 retains the contradiction. A human assumption cannot replace S1 in A2.
        return (self.http_source == "DOCUMENTED" and self.status == "200" and
                (self.exercise, self.data_source, self.shape) in (
                    ("A2", "DOCUMENTED", "array"), ("A1", "HUMAN_CONFIRMED", "object")))

    def selection(self):
        if not self.ready:
            raise ValueError
        return ROUTE, 200, self.shape


class Review:
    def __init__(self):
        self.reset()

    def reset(self):
        self.draft = self.reviewed = self.ticket = self.deadline = None

    def edit(self, **fields):
        self.reset()
        self.draft = Draft(**fields)

    def approve(self):
        if self.draft is None or not self.draft.ready or self.reviewed is not None:
            raise ValueError
        self.reviewed = self.draft

    def prepare(self, now):
        if (self.reviewed is None or self.draft is not self.reviewed or self.ticket is not None
                or type(now) is not float or not isfinite(now) or not now < now + 30):
            raise ValueError
        self.ticket = object()
        self.deadline = now + 30
        return self.ticket

    def consume(self, ticket, now):
        current, valid, deadline = self.reviewed, self.ticket, self.deadline
        same = self.draft is current
        self.reset()
        if (valid is None or valid is not ticket or current is None or not same or
                type(now) is not float or not deadline - 30 <= now < deadline):
            return None
        return current.selection()
