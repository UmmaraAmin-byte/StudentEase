"""Prepared answers in place of the AI service, so that loading needs no key and no quota.

Every answer still goes through the same checks as a real one: a question is stored only if its
quote is in the document, and the agents may only use the tools on their list.
"""

import re
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from pydantic import BaseModel

from app.agents.minds import Decision, Requests
from app.demo.course import Course, Question, Section
from app.platform import llm
from app.services.assistant import ChatAnswer
from app.services.drafts import BriefFound, DraftWritten
from app.services.marking import MarkList
from app.services.passages import key, plain
from app.services.questions import QuestionList
from app.services.topic_builder import OrderList, SourceList, TopicList

WRITTEN = ("short", "long", "scenario", "programming")


class Script:
    """Answers about one course at a time. A question is given out once."""

    def __init__(self) -> None:
        self.course: Course
        self.unasked: dict[str, list[Question]] = {}
        self.reserved = False  # True while the tests that stay open are made

    def use(self, course: Course) -> None:
        self.course = course
        self.unasked.setdefault(course.code, [q for t in course.topics for q in t.questions])

    @property
    def left(self) -> list[Question]:
        return self.unasked[self.course.code]

    def ask[T: BaseModel](
        self,
        user_id: uuid.UUID,
        instruction: str,
        material: str,
        answer: type[T],
        waiting: bool = False,
        on_tokens: Callable[[int], None] = lambda _: None,
    ) -> T:
        make: dict[type[BaseModel], Callable[[str, str], dict[str, Any]]] = {
            TopicList: self._topics,
            SourceList: self._sources,
            OrderList: self._order,
            QuestionList: self._questions,
            MarkList: self._marks,
            ChatAnswer: self._chat,
            BriefFound: self._split,
            DraftWritten: self._draft,
            Decision: self._decide,
            Requests: self._choose,
        }
        reply = answer.model_validate(make[answer](instruction, material))
        on_tokens((len(instruction) + len(material) + len(reply.model_dump_json())) // 4)
        return reply

    # --- Reading what was sent ---------------------------------------------------------

    @staticmethod
    def _passages(material: str) -> list[tuple[int, str]]:
        found = re.findall(r'<passage id="(\d+)">\n(.*?)\n</passage>', material, re.S)
        return [(int(n), key(text)) for n, text in found]

    @classmethod
    def _holding(cls, material: str, quote: str) -> int | None:
        return next((n for n, text in cls._passages(material) if key(quote) in text), None)

    # --- The topic map -----------------------------------------------------------------

    def _topics(self, _: str, material: str) -> dict[str, Any]:
        return {
            "topics": [
                {
                    "name": t.name,
                    "part_of": None,
                    "weight_percent": t.weight,
                    "passage": self._holding(material, t.name) or 0,
                    "quote": t.name,
                }
                for t in self.course.topics
            ]
        }

    def _sources(self, _: str, material: str) -> dict[str, Any]:
        sources, conflicts = [], []
        clash = self.course.conflict
        for number, name in re.findall(r'<topic id="(\d+)">(.*?)</topic>', material):
            topic = next(t for t in self.course.topics if plain(t.name) == name)
            sections: list[Section] = topic.sections
            for section in sections:
                if at := self._holding(material, section.sentences[0]):
                    sources.append(
                        {
                            "topic": int(number),
                            "passage": at,
                            "concept": section.title,
                            "quote": section.sentences[0],
                        }
                    )
            if clash and clash.topic == topic.name:
                a, b = self._holding(material, clash.quote), self._holding(material, clash.other)
                if a and b:
                    conflicts.append(
                        {
                            "topic": int(number),
                            "passage_a": a,
                            "quote_a": clash.quote,
                            "passage_b": b,
                            "quote_b": clash.other,
                            "explanation": clash.explanation,
                        }
                    )
        return {"sources": sources, "conflicts": conflicts}

    def _order(self, _: str, material: str) -> dict[str, Any]:
        numbers = {
            name: int(n) for n, name in re.findall(r'<topic id="(\d+)">(.*?)</topic>', material)
        }
        return {
            "links": [
                {
                    "learn_first": numbers[plain(t.after)],
                    "then": numbers[plain(t.name)],
                    "reason": t.why,
                    "quote": None,
                    "passage": None,
                }
                for t in self.course.topics
                if t.after
            ]
        }

    # --- Tests -------------------------------------------------------------------------

    def _questions(self, _: str, material: str) -> dict[str, Any]:
        found = []
        orders = re.findall(r'<order id="(\d+)" type="(\w+)" level="(\w+)">(.*?)</order>', material)
        for number, kind, level, topic in orders:
            question = next(
                (
                    q
                    for q in self.left
                    if plain(q.topic) == topic
                    and q.type == kind
                    and q.reserved == self.reserved
                    and (q.level == level or kind in WRITTEN)
                    and self._holding(material, q.quote)
                ),
                None,
            )
            at = self._holding(material, question.quote) if question else None
            if question is None or at is None:
                continue
            self.left.remove(question)
            found.append(
                {
                    "order": int(number),
                    "question": question.body,
                    "options": [
                        {"text": text, "correct": not why, "misconception": why}
                        for text, why in question.options
                    ],
                    "is_true": question.key == "true" if kind == "true_false" else None,
                    "accepted": question.key.split("|") if kind == "blank" else [],
                    "marking_points": question.points,
                    "explanation": question.explanation,
                    "passage": at,
                    "quote": question.quote,
                }
            )
        return {"questions": found}

    def written(self, body: str) -> Question:
        return next(
            q for t in self.course.topics for q in t.questions if plain(q.body) == plain(body)
        )

    def _marks(self, _: str, material: str) -> dict[str, Any]:
        marks = []
        for number, body in re.findall(
            r'<answer id="(\d+)">\n<question>(.*?)</question>', material, re.S
        ):
            question = self.written(body)
            points = [(*mark.split(":", 1), "")[:2] for mark in question.marks]
            belief, words = question.misconception or (None, None)
            marks.append(
                {
                    "answer": int(number),
                    "points": [
                        {"point": n, "marks": float(value), "evidence": evidence}
                        for n, (value, evidence) in enumerate(points, 1)
                    ],
                    "feedback": question.feedback,
                    "misconception": belief,
                    "misconception_evidence": words,
                    "confidence": question.confidence,
                }
            )
        return {"marks": marks}

    # --- The assistant -----------------------------------------------------------------

    def _chat(self, _: str, material: str) -> dict[str, Any]:
        asked = material.rsplit("<question>", 1)[1].split("</question>", 1)[0]
        turn = next(t for c in self.course.chats for t in c.turns if plain(t.ask) == asked)
        return {
            "answered": bool(turn.answer),
            "paragraphs": [
                {
                    "text": text,
                    "citations": [{"passage": self._holding(material, quote) or 0, "quote": quote}],
                }
                for text, quote in turn.answer
            ],
            "general": turn.general,
        }

    # --- Assignments -------------------------------------------------------------------

    def _split(self, _: str, material: str) -> dict[str, Any]:
        sheet = next(a for a in self.course.assignments if plain(a.parts[1].question) in material)
        return {
            "title": sheet.title,
            "parts": [
                {"label": p.heading, "question": p.question, "marks": p.marks}
                for p in sheet.parts
                if p.question
            ],
        }

    def _draft(self, _: str, material: str) -> dict[str, Any]:
        found = re.findall(
            r'<part id="(\d+)"(?: section="(.*?)")?[^>]*>\n?(.*?)\n?</part>', material, re.S
        )
        written = []
        for number, section, question in found:
            part = next(
                p
                for a in self.course.assignments
                for p in a.parts
                if (plain(p.question) == question if question else p.heading == section)
            )
            written.append(
                {
                    "part": int(number),
                    "pieces": [
                        {
                            "text": text,
                            "citations": [
                                {"passage": self._holding(material, quote) or 0, "quote": quote}
                            ]
                            if quote
                            else [],
                        }
                        for text, quote in part.pieces
                    ],
                    "add_yourself": part.add,
                    "viva": [{"question": q, "answer": a} for q, a in part.viva],
                }
            )
        return {"parts": written}

    # --- The agents --------------------------------------------------------------------

    def _decide(self, _: str, material: str) -> dict[str, Any]:
        log = material.rsplit("<log>", 1)[1]
        first = "Active study plan: none" in material
        planned = "create_study_plan" in log or "update_study_plan" in log
        if planned:
            reason, agent, task = "The plan is made, so the goal is reached", "finish", ""
        elif first and "get_course_syllabus" not in log:
            reason = "The plan must follow the topics of the exam and their order"
            agent, task = "knowledge_mapping", "Read the topics, their weights and their order"
        elif "get_student_performance" not in log:
            reason = "The plan must start from what you know now"
            agent, task = "performance_intelligence", "Find the weakest topics"
        else:
            reason = "The results show what matters most, so the plan can follow them"
            agent, task = "learning_strategy", "Make the plan from the newest results"
        return {"reason": reason, "next": agent, "task": task, "question": ""}

    def _choose(self, instruction: str, material: str) -> dict[str, Any]:
        def wish(tool: str, reason: str, advice: list[dict[str, Any]] | None = None) -> Any:
            return {
                "tool": tool,
                "reason": reason,
                "topics": [],
                "query": None,
                "answer": None,
                "test_kind": None,
                "count": None,
                "topic_advice": advice or [],
            }

        if "You are the knowledge mapping" in instruction:
            wishes = [
                wish("get_course_syllabus", "It shows how much each topic counts in the exam"),
                wish("get_course_materials", "It shows which topics have no lecture yet"),
            ]
        elif "You are the performance intelligence" in instruction:
            wishes = [
                wish("get_student_performance", "Your answers show where points are still lost"),
                wish("generate_readiness_report", "It shows how far you are from your goal"),
            ]
        else:
            names = dict(re.findall(r"^(\d+)\. (.*?)(?: \(no material\))?$", material, re.M))
            advice = [
                {
                    "topic": int(n),
                    "start": "practice" if t.skill[0] >= 0.5 else "read",
                    "advice": t.advice,
                }
                for n, name in names.items()
                for t in self.course.topics
                if plain(t.name) == name
            ]
            first = "Active study plan: none" in material
            wishes = [
                wish(
                    "create_study_plan" if first else "update_study_plan",
                    "The days go to the topics that bring the most points"
                    if first
                    else "Your new test results changed what matters most",
                    advice,
                )
            ]
        return {"requests": wishes}


@contextmanager
def playing(script: Script) -> Iterator[None]:
    """While this is open, the script answers in this process, and nothing is sent anywhere."""
    ask, is_configured = llm.ask, llm.is_configured
    llm.ask, llm.is_configured = script.ask, lambda: True  # type: ignore[assignment]
    try:
        yield
    finally:
        llm.ask, llm.is_configured = ask, is_configured
