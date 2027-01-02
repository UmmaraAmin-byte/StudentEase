# Learning from the app's own students

This file is written by `python -m training.learning`. Every number comes from that run.

The app trains `mastery-v2` further on the answers of its students who allow it
([how](../service/learn.py)). It does not have enough students yet, so real university students of a
database course (DBE-KT22, see the [model report](mastery-v2.md)) play them here. Some are the class that
the model learns from. The test is always the same 400 other students with
50,967 answers, whom it never sees.

| Class | Answers | Passed the check | ROC-AUC | Brier score (lower is better) | Worst class | Too hopeful by, in points |
| --- | --- | --- | --- | --- | --- | --- |
| Before | | | 0.649 | 0.1782 | | +8.9 |
| 10 | 1,372 | 1 of 5 | 0.675 | 0.1703 | 0.1717 | +2.2 |
| 30 | 3,847 | 5 of 5 | 0.684 | 0.1687 | 0.1690 | +0.8 |
| 60 | 7,653 | 5 of 5 | 0.692 | 0.1676 | 0.1681 | +0.1 |
| 120 | 15,056 | 5 of 5 | 0.698 | 0.1665 | 0.1668 | -0.1 |
| 300 | 37,639 | 2 of 2 | 0.701 | 0.1655 | 0.1655 | -0.1 |

Rows are averages over the classes. "Passed the check" counts the trainings that the app would have
used: the error for unseen students must become smaller by more than chance.

## What this shows, and what not

- The tested model learned from school pupils and is too hopeful for these students. A class of 30
  is enough to correct most of that, and to order the students better.
- It is one course. The students of the app take many, so its gains can be smaller. That is why each
  training is checked on students it has not seen, and is not used if it does not help.
- Nothing that was learned here is part of the app.
