"""The inputs of the exam model, counted from the marks a student has so far. Training and the
live service both use this code. Every mark is a percentage.

A better mark can only raise the first three, so it can never lower the prediction. What kind of
work it was is left out on purpose: with it, the model was worse on a course it had not seen.
"""

from collections.abc import Sequence

FEATURES = ("average", "lowest", "highest", "done")
FEWEST_MARKS = 2


def inputs(marks: Sequence[tuple[float, float]], done: float) -> list[float]:
    """The numbers in the order of FEATURES. Each mark comes with what it counts in the course.
    `done` is the share of the work before the exam that has a mark, from 0 to 1."""
    percents = [percent for percent, _ in marks]
    total = sum(weight for _, weight in marks)
    if total:
        average = sum(percent * weight for percent, weight in marks) / total
    else:
        average = sum(percents) / len(percents)
    return [average, min(percents), max(percents), done]
