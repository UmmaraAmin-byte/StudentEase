"""The graded work of a course, as practice: what a quiz, a midterm or a lab exam looks like."""

import random
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Category, Chunk, Material, Page, Paper, QuestionType, Status
from app.errors import AppError

T = QuestionType
SAMPLES = 4
SAMPLE_LENGTH = 700
_chooser = random.SystemRandom()


@dataclass(frozen=True)
class Blueprint:
    minutes: int | None  # None for work at home, which has no clock
    shortest: int | None  # a project cannot be cut in half, and a written exam can
    counts: dict[QuestionType, int]
    like: tuple[Category, ...]  # documents that show how the teacher asks
    about: str  # for the LLM


# Our own choice of a usual paper. The teacher decides the real one, so the samples matter more.
BLUEPRINTS = {
    Paper.quiz: Blueprint(
        15, 15, {T.mcq: 4, T.short: 2}, (Category.past_paper,),
        "A short class quiz on what was taught lately.",
    ),
    Paper.assignment: Blueprint(
        None, None, {T.scenario: 2, T.long: 2}, (Category.assignment, Category.past_paper),
        "A take-home assignment. Each question needs thinking, applying and explaining, and not "
        "a sentence that can be copied from the lecture.",
    ),
    Paper.midterm: Blueprint(
        90, 45, {T.mcq: 10, T.short: 5, T.scenario: 2, T.long: 2}, (Category.past_paper,),
        "A midterm exam in a hall, without notes.",
    ),
    Paper.final: Blueprint(
        180, 90, {T.mcq: 20, T.short: 10, T.scenario: 4, T.long: 4}, (Category.past_paper,),
        "The final exam of the course, in a hall, without notes. Questions may join topics.",
    ),
    Paper.lab_assignment: Blueprint(
        None, None, {T.programming: 3}, (Category.lab_manual, Category.assignment),
        "A lab assignment: small practical tasks like those of a lab manual.",
    ),
    Paper.lab_midterm: Blueprint(
        90, 90, {T.short: 3, T.project: 1}, (Category.lab_manual, Category.assignment),
        "A lab midterm: one small project, and short viva questions on how and why.",
    ),
    Paper.lab_final: Blueprint(
        120, 120, {T.short: 5, T.programming: 1, T.project: 1},
        (Category.lab_manual, Category.assignment),
        "A lab final: one project that joins the practical work of the course, one smaller task, "
        "and short viva questions on how and why.",
    ),
}  # fmt: skip


def time(paper: Paper, minutes: int | None) -> int | None:
    """The time for it. Without a wish it is the full time."""
    plan = BLUEPRINTS[paper]
    if minutes is None or plan.minutes is None or plan.shortest is None:
        return plan.minutes
    if not plan.shortest <= minutes <= plan.minutes:
        message = f"Choose {plan.shortest} to {plan.minutes} minutes"
        if plan.shortest == plan.minutes:
            message = f"This one always takes {plan.minutes} minutes"
        raise AppError(422, "invalid_input", message, {"minutes": message})
    return minutes


def questions(paper: Paper, minutes: int | None) -> list[QuestionType]:
    """The questions that fit: fewer of each type in a shorter paper."""
    plan = BLUEPRINTS[paper]
    part = minutes / plan.minutes if minutes and plan.minutes else 1
    return [t for t, n in plan.counts.items() for _ in range(max(1, round(n * part)))]


def documents(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> dict[Category, int]:
    """How many documents of each kind can be read."""
    rows = db.execute(
        select(Material.category, func.count())
        .where(
            Material.user_id == user_id,
            Material.course_id == course_id,
            Material.status == Status.ready,
        )
        .group_by(Material.category)
    )
    return {category: n for category, n in rows}


def samples(db: Session, user_id: uuid.UUID, course_id: uuid.UUID, paper: Paper) -> list[str]:
    """Pieces of the teacher's own papers, from the first kind of document that exists."""
    for category in BLUEPRINTS[paper].like:
        found = db.scalars(
            select(Chunk.text)
            .join(Page, Page.id == Chunk.page_id)
            .join(Material, Material.id == Page.material_id)
            .where(
                Chunk.user_id == user_id,
                Chunk.course_id == course_id,
                Material.category == category,
                Material.status == Status.ready,
            )
            .limit(200)
        ).all()
        if found:
            picked = _chooser.sample(list(found), min(SAMPLES, len(found)))
            return [text[:SAMPLE_LENGTH] for text in picked]
    return []
