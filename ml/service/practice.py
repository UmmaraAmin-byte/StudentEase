"""An invented class, to show the training without the answers of any real student.

These students know less than the school pupils of the tested model, and they are slow where
they are unsure. So there is something to learn, and that the training finds it proves only that
the training works.
"""

import numpy as np

from features.history import LEVELS
from service.learn import Answered

KINDS = {"mcq": (60, 0.25), "true_false": (30, 0.5), "blank": (45, 0.0)}  # seconds, lucky guesses
HARDER = (-0.9, 0.0, 0.9)
TOPICS = 8


def students(count: int, seed: int) -> list[list[Answered]]:
    random = np.random.default_rng(seed)
    topics = random.normal(0, 0.5, TOPICS)
    found = []
    for _ in range(count):
        ability = random.normal(-0.1, 0.8)
        skill = ability + topics + random.normal(0, 0.7, TOPICS)
        pace = random.normal(0, 0.3)
        answers = []
        for i in range(int(random.integers(30, 80))):
            topic, level = int(random.integers(TOPICS)), int(random.integers(3))
            kind = str(random.choice(list(KINDS)))
            usual, luck = KINDS[kind]
            knows = 1 / (1 + np.exp(-1.6 * (skill[topic] - HARDER[level])))
            right = bool(random.random() < luck + (1 - luck) * knows)
            slow = 0.6 * (0.5 - knows) + random.normal(pace, 0.3)
            answers.append(
                Answered(
                    topic=f"t{topic}",
                    right=right,
                    level=LEVELS[level],
                    kind=kind,
                    seconds=float(usual * np.exp(slow)),
                    days_before=int(random.integers(1, 4)) if i % 10 == 0 and i else 0,
                )
            )
            skill[topic] += 0.06  # practice helps
        found.append(answers)
    return found
