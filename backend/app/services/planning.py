"""The rules of a study plan: what matters most, and what fits on which day.

Nothing here reads the database or asks an LLM, so the same facts always give the same plan.
"""

import math
import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import mean

from app.db.models import Activity

DEFAULT_GOAL = 0.7  # used while the student has not set a target grade
NEEDED_LATER = 1.25  # a topic counts more when a later one builds on it
INTERVALS = (1, 3, 7, 14)  # days after learning a topic
MINUTES = {Activity.read: 30, Activity.practice: 30, Activity.revise: 15, Activity.mock: 60}
SHORTEST = 10  # minutes. A shorter gap in a day is left free.
MOST_SESSIONS = 6
LONGEST_PLAN = 120  # days
WEAK = 0.6


@dataclass(frozen=True)
class Fact:
    """What the plan knows about one topic."""

    id: uuid.UUID
    name: str
    parent: uuid.UUID | None
    share: float | None  # of the exam, in percent, if it is known
    mastery: float | None  # None before the first prediction
    answers: int
    has_material: bool


def shares(facts: Sequence[Fact]) -> dict[uuid.UUID, float]:
    """Each topic's part of the exam. They add up to 1. Only topics without parts are studied.

    A chapter's share is divided among the parts that have none of their own. A topic with no
    known share gets an equal part of what is left, or counts as an average one.
    """
    parts: dict[uuid.UUID, list[Fact]] = {}
    known_ids = {f.id for f in facts}
    for f in facts:
        if f.parent in known_ids and f.parent is not None:
            parts.setdefault(f.parent, []).append(f)
    given = {f.id: f.share for f in facts}
    for parent, children in parts.items():
        open_ones = [c for c in children if c.share is None]
        whole = given[parent]
        if whole is not None and open_ones:
            left = max(0.0, whole - sum(c.share or 0 for c in children))
            given |= {c.id: left / len(open_ones) for c in open_ones}
    leaves = [f.id for f in facts if f.id not in parts]
    known = [s for i in leaves if (s := given[i])]
    unknown = sum(given[i] is None for i in leaves)
    usual = mean(known) if known else 1.0
    if unknown and known and sum(known) < 100:
        usual = min(usual, (100 - sum(known)) / unknown)
    raw = {i: usual if (share := given[i]) is None else share for i in leaves}
    total = sum(raw.values())
    if not total:
        return {i: 1 / len(raw) for i in raw}
    return {i: value / total for i, value in raw.items()}


def priorities(
    facts: Sequence[Fact], links: Collection[tuple[uuid.UUID, uuid.UUID]], goal: float
) -> dict[uuid.UUID, float]:
    """share × max(0, goal - mastery) × 1.25 if a later exam topic builds on it. Highest first.

    A topic with no prediction yet counts as unknown, so its mastery is 0.
    """
    share = shares(facts)
    needed = {a for a, b in links if share.get(b)}
    found = {
        f.id: share[f.id]
        * max(0.0, goal - (f.mastery or 0.0))
        * (NEEDED_LATER if f.id in needed else 1)
        for f in facts
        if f.id in share
    }
    order = {f.id: i for i, f in enumerate(facts)}
    return dict(sorted(found.items(), key=lambda x: (-x[1], order[x[0]])))


def revision_days(learned: date, exam: date) -> list[tuple[date, int]]:
    """The days to revise, each with its distance from learning the topic.

    When the exam is less than 14 days after that, the same steps are squeezed in before it.
    """
    room = (exam - learned).days - 1
    if room < 1:
        return []
    last = INTERVALS[-1]
    steps = INTERVALS if room >= last else [max(1, round(i * room / last)) for i in INTERVALS]
    return [(learned + timedelta(days=i), i) for i in sorted(set(steps))]


@dataclass
class Task:
    topic: uuid.UUID | None  # None is a mock exam of the whole course
    activity: Activity
    due: date
    minutes: int
    interval: int | None = None


@dataclass
class Schedule:
    tasks: list[Task] = field(default_factory=list)
    left_out: list[uuid.UUID] = field(default_factory=list)  # topics that did not fit


def build(
    today: date,
    exam: date,
    free: Mapping[date, int],
    facts: Sequence[Fact],
    links: Collection[tuple[uuid.UUID, uuid.UUID]],
    goal: float,
    activities: Mapping[uuid.UUID, Activity] | None = None,
    learned: Mapping[uuid.UUID, date] | None = None,
) -> Schedule:
    """Place the work before the exam, without ever passing the free minutes of a day.

    `activities` is what the Learning Strategy agent chose to start each topic with.
    `learned` holds the topics whose learning tasks are done, with the day.
    """
    days = [today + timedelta(days=i) for i in range(min((exam - today).days, LONGEST_PLAN))]
    left = {d: max(0, free.get(d, 0)) for d in days}
    plan = Schedule()
    ranked = priorities(facts, links, goal)
    by_id = {f.id: f for f in facts}
    activities, learned = activities or {}, learned or {}

    def place(topic: uuid.UUID | None, kind: Activity, day: date, interval: int | None) -> bool:
        """On this day or the first later one with room."""
        taken = {
            t.due for t in plan.tasks if t.topic == topic and kind == Activity.revise == t.activity
        }
        for d in days:
            if d >= day and left[d] >= min(MINUTES[kind], max(SHORTEST, max(left.values()))):
                minutes = min(MINUTES[kind], left[d])
                # Revising twice on one day is no spacing, so the second one is left out.
                if minutes < SHORTEST or d in taken:
                    return False
                left[d] -= minutes
                plan.tasks.append(Task(topic, kind, d, minutes, interval))
                return True
        return False

    # A rehearsal of the whole exam, close to it but not on the last evening.
    if len(days) >= 5:
        mock = days[-3]
        if left[mock] >= SHORTEST:
            place(None, Activity.mock, mock, None)

    share = shares(facts)
    wanted = {t: _sessions(by_id[t], p, activities.get(t)) for t, p in ranked.items() if share[t]}
    for t in learned:
        # Learned before, so only a topic that is still weak gets new sessions.
        if t in wanted and (by_id[t].mastery or 0) >= goal:
            wanted[t] = []
    order = _in_learning_order([t for t in wanted if wanted[t]], links, ranked)
    # Every topic keeps room for its revision, so the first rounds take the sessions one by one.
    room = sum(left.values()) * 0.75
    chosen: dict[uuid.UUID, list[Activity]] = {t: [] for t in order}
    for turn in range(MOST_SESSIONS):
        for t in ranked:
            if t in chosen and turn < len(wanted[t]) and room > 0:
                chosen[t].append(wanted[t][turn])
                room -= MINUTES[wanted[t][turn]]

    ends: dict[uuid.UUID, date] = {}
    for t in order:
        for kind in chosen[t]:
            # The second session comes the next day at the earliest, because spacing helps memory.
            if place(t, kind, ends[t] + timedelta(days=1) if t in ends else today, None):
                ends[t] = plan.tasks[-1].due
        if t not in ends:
            plan.left_out.append(t)

    for t in ranked:
        if not share[t]:
            continue
        start = ends.get(t) or learned.get(t)
        if start is None:
            if wanted.get(t):
                continue
            start = today - timedelta(days=1)  # known already, so it only needs refreshing
        for day, interval in revision_days(start, exam):
            if day >= today:
                place(t, Activity.revise, day, interval)
    # Within a day: revision first, then the learning order.
    plan.tasks.sort(key=lambda x: (x.due, x.activity != Activity.revise))
    return plan


def _sessions(fact: Fact, priority: float, start: Activity | None) -> list[Activity]:
    """How many sessions a topic needs, and of which kind."""
    if priority <= 0:
        return []
    known = fact.mastery or 0.0
    count = min(MOST_SESSIONS, 1 + math.ceil((1 - known) * 4))
    if start is None:
        start = Activity.read if known < WEAK else Activity.practice
    if not fact.has_material:
        start = Activity.read  # questions are made from material, so practice is not possible
        return [start] * min(count, 2)
    return [start, *[Activity.practice] * (count - 1)]


def _in_learning_order(
    topics: Sequence[uuid.UUID],
    links: Collection[tuple[uuid.UUID, uuid.UUID]],
    ranked: Mapping[uuid.UUID, float],
) -> list[uuid.UUID]:
    """The most important first, but never before a topic that it builds on."""
    before: dict[uuid.UUID, list[uuid.UUID]] = {t: [] for t in topics}
    for a, b in links:
        if a in before and b in before:
            before[b].append(a)
    done: dict[uuid.UUID, None] = {}

    def add(topic: uuid.UUID, path: frozenset[uuid.UUID]) -> None:
        if topic in done or topic in path:
            return
        for first in sorted(before[topic], key=lambda t: -ranked[t]):
            add(first, path | {topic})
        done[topic] = None

    for t in topics:
        add(t, frozenset())
    return list(done)


def share_changed(old: Collection[Task], new: Collection[Task]) -> float:
    """The part of the remaining tasks that is different."""

    def names(tasks: Collection[Task]) -> set[tuple[object, ...]]:
        return {(t.topic, t.activity, t.due, t.minutes) for t in tasks}

    a, b = names(old), names(new)
    return max(len(a - b), len(b - a)) / max(1, len(a))
