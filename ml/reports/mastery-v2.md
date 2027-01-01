# Mastery model: mastery-v2

This file is written by `python -m training.train`. Every number comes from that run.

The model predicts whether a student will answer their next question on a topic right. The app
uses it as mastery: the chance of answering a medium question on the topic today.

## Data

XES3G5M (Liu et al., 2023), school mathematics in China, under the
[MIT licence](https://github.com/ai4ed/XES3G5M/blob/main/LICENSE), which allows commercial use. We take
9,000 of its 18,066 students, drawn at random, the first answer to each question, and at most
300 answers per student. It has no response times, so the model does not use the pace of a student.

| Group | Students | Answers |
| --- | --- | --- |
| Train | 6,314 | 1,654,488 |
| Validation | 901 | 236,764 |
| Test | 1,785 | 466,095 |

A student is in one group only. Inputs use earlier answers only, and questions shown together do
not see each other's result. The levels of the questions come from training students only. Half of
the validation students chose the model and the other half calibrated it. The test students were
used once, after that.

## Comparison on test students

Ranges are 95%, from resampling students 200 times.

| Model | ROC-AUC | Brier score (lower is better) | Accuracy | Precision | Recall | F1 | Calibration error |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Always the average | 0.500 (0.500 to 0.500) | 0.1691 (0.1658 to 0.1724) | 0.784 | 0.784 | 1.000 | 0.879 | 0.008 |
| Average of the topic | 0.614 (0.612 to 0.617) | 0.1635 (0.1605 to 0.1666) | 0.785 | 0.786 | 0.998 | 0.879 | 0.002 |
| Logistic regression | 0.772 (0.768 to 0.777) | 0.1409 (0.1387 to 0.1435) | 0.799 | 0.818 | 0.956 | 0.882 | 0.008 |
| Random Forest | 0.753 (0.748 to 0.757) | 0.1486 (0.1461 to 0.1512) | 0.790 | 0.791 | 0.995 | 0.881 | 0.049 |
| XGBoost | 0.776 (0.772 to 0.781) | 0.1399 (0.1375 to 0.1425) | 0.801 | 0.820 | 0.955 | 0.883 | 0.005 |
| Random Forest, no direction rule | 0.776 (0.771 to 0.780) | 0.1400 (0.1377 to 0.1426) | 0.800 | 0.819 | 0.958 | 0.883 | 0.001 |
| XGBoost, no direction rule | 0.777 (0.772 to 0.781) | 0.1398 (0.1375 to 0.1423) | 0.801 | 0.820 | 0.956 | 0.883 | 0.002 |
| Chosen, calibrated | 0.776 (0.772 to 0.781) | 0.1398 (0.1375 to 0.1424) | 0.801 | 0.818 | 0.959 | 0.883 | 0.003 |

**Chosen: XGBoost**, by its Brier score on validation students. A simpler model is taken when
the difference could be chance. The models must follow one rule: more right answers never lower the
prediction, and a harder question never raises it. The last rows of the table show what the rule costs.

Confusion matrix of the chosen model at 50%: 350,544 right answers predicted right, 22,661 wrong ones
predicted wrong, 77,832 wrong ones predicted right, 15,058 right ones predicted wrong.

![Calibration](mastery-v2-calibration.png)

### Settings that were tried

| Model | Settings | Brier score on validation |
| --- | --- | --- |
| Logistic regression | C 0.01 | 0.14176 |
| Logistic regression | C 1.0 | 0.14176 |
| Random Forest | min_samples_leaf 30, trees 150 | 0.14970 |
| Random Forest | min_samples_leaf 100, trees 150 | 0.14971 |
| XGBoost | max_depth 3, trees 491 | 0.14081 |
| XGBoost | max_depth 5, trees 239 | 0.14067 |
| XGBoost | max_depth 7, trees 150 | 0.14062 |

## What the model depends on

![Importance](mastery-v2-importance.png)

| Experiment | Test answers | ROC-AUC | Brier score |
| --- | --- | --- | --- |
| All inputs | 466,095 | 0.776 | 0.1399 |
| Without question level | 466,095 | 0.699 | 0.1538 |
| Without this student's history | 466,095 | 0.696 | 0.1535 |
| Without the history on the topic | 466,095 | 0.773 | 0.1409 |
| Trained on earlier dates, tested on new students later | 140,511 | 0.785 | 0.1325 |

The history on the topic adds little: 0.776 with it and
0.773 without it. Half of the test answers are
the first on their topic, so there is often no such history. Overall ability and the level of the
question decide most of a prediction. Two topics of one student therefore get similar predictions
until there are several answers on each.

## Where it is wrong

The spread is how far students really are from their prediction, after taking away the part that is
chance. It is measured on validation students and sets the range that the app shows. The last column
repeats it on test students as a check.

| Earlier answers on the topic | Test answers | ROC-AUC | Brier score | Spread | Spread on test |
| --- | --- | --- | --- | --- | --- |
| 0 | 237,966 | 0.773 | 0.1444 | 0.114 | 0.109 |
| 1 to 2 | 139,780 | 0.780 | 0.1351 | 0.119 | 0.113 |
| 3 to 4 | 51,855 | 0.778 | 0.1335 | 0.118 | 0.119 |
| 5 to 9 | 30,791 | 0.777 | 0.1356 | 0.123 | 0.114 |
| 10 or more | 5,703 | 0.784 | 0.1441 | 0.110 | 0.122 |

## University students

DBE-KT22 (Abdelrahman et al., 2022): a database course at the Australian National University,
1,261 students, 158,038 answers. The teachers set the level of each question, as the question writer
does in the app. The model was not trained or adjusted on it. ROC-AUC 0.649, Brier score 0.1781
(always guessing these students' average gives 0.1791), calibration error 0.089.

This is clearly weaker than on the school students. The model is too hopeful here: it expects
85.5% right answers on average, and 76.6% were right. A simple model fitted on half of these
students with the same inputs reaches ROC-AUC 0.685 and Brier score 0.1649 on the other half, so
these inputs cannot do much better on this course, but their level can be corrected. That needs
answers from this app's own students. Until then the app says that the estimates can be too high.

| Earlier answers on the topic | Spread here | Average error, below zero is too hopeful |
| --- | --- | --- |
| 0 | 0.124 | -0.033 |
| 1 to 2 | 0.137 | -0.056 |
| 3 to 4 | 0.129 | -0.047 |

## Limits

- It learned from school children. The test above covers one course at one university, and its
  students chose what to practise. Other courses are not measured.
- In training, a level is the measured share of wrong answers. In the app it is the level the
  question was written for, which can be wrong.
- Multiple-choice answers can be lucky guesses, in the data and in the app.
- The model knows only answers. It does not know what a student read or was taught elsewhere.
- Mastery is a chance of a right answer, not a promise of an exam mark.

Seed 20260. scikit-learn 1.10.0, xgboost-cpu 3.5.0, pandas 3.1.2, numpy 2.6.0, python 3.13.18.
