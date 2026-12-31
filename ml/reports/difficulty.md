# Question difficulty: comparison of classifiers

This file is written by `python -m training.difficulty`. Every number comes from that run.

The task: read a question with its options, without the passage it is about, and name the exam it
comes from: middle school, high school or college. Data: RACE (Lai et al., 2017) and RACE-C (Liang
et al., 2019), for non-commercial research. 17,945 questions train, 2,100 test, the same number for each
level. No passage is in both groups. Marks and spaces are removed, because the two sources write them
differently.

| Method | Accuracy (95% range) | Macro F1 |
| --- | --- | --- |
| Most common level | 0.333 (0.303 to 0.368) | 0.167 |
| Length and word shape | 0.563 (0.535 to 0.591) | 0.554 |
| Words, logistic regression | 0.711 (0.683 to 0.740) | 0.712 |
| Words, linear SVM | 0.707 (0.681 to 0.735) | 0.704 |
| Words and shape, logistic regression | 0.714 (0.688 to 0.740) | 0.714 |

Rows are the real level and columns the predicted one, for “Words and shape, logistic regression”:

| | middle | high | college |
| --- | --- | --- | --- |
| middle | 559 | 128 | 13 |
| high | 136 | 430 | 134 |
| college | 45 | 144 | 511 |

College questions come from another source than the other two, so a part of the result can be the
source and not the difficulty. Middle against high school, from one source:

| Method | Accuracy (95% range) | Macro F1 |
| --- | --- | --- |
| Most common level | 0.500 (0.469 to 0.535) | 0.333 |
| Length and word shape | 0.711 (0.686 to 0.735) | 0.711 |
| Words, logistic regression | 0.799 (0.777 to 0.821) | 0.799 |
| Words, linear SVM | 0.799 (0.776 to 0.820) | 0.799 |
| Words and shape, logistic regression | 0.801 (0.776 to 0.825) | 0.801 |

## What this does and does not show

The words of a question say something about its level: every method beats the most common level. The
level here is the school grade of an English reading exam. It is not the difficulty of a question
within one university course. So the app does not use this classifier. A question keeps the level that
it was written for, and the adaptive quiz follows real answers.

To test it on real course questions, label about 600 of them yourself in a file with the columns
`question`, `options` and `level`, see `training/labels-example.csv`. Then run
`python -m training.difficulty --labels your-file.csv`. Use it only if it clearly beats the most common
level there.
