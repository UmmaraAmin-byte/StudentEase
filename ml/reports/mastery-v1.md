# Mastery model: mastery-v1

This file is written by `python -m training.train`. Every number comes from that run.

The model predicts whether a student will answer their next question on a topic right. The app
uses it as mastery: the chance of answering a medium question on the topic today.

## Data

EdNet KT1 (Choi et al., 2020), practice for the TOEIC English test in South Korea, under
[CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). The model may therefore not be
used commercially. We take the first 20,000 students of the first file, the first answer to each
question, and at most 300 answers per student.

| Group | Students | Answers |
| --- | --- | --- |
| Train | 13,999 | 666,601 |
| Validation | 1,995 | 92,476 |
| Test | 4,006 | 186,580 |

A student is in one group only. Inputs use earlier answers only, and questions shown together do
not see each other's result. The levels of the questions come from training students only. Half of
the validation students chose the model and the other half calibrated it. The test students were
used once, after that.

## Comparison on test students

Ranges are 95%, from resampling students 200 times.

| Model | ROC-AUC | Brier score (lower is better) | Accuracy | Precision | Recall | F1 | Calibration error |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Always the average | 0.500 (0.500 to 0.500) | 0.2405 (0.2392 to 0.2417) | 0.598 | 0.598 | 1.000 | 0.749 | 0.016 |
| Average of the topic | 0.621 (0.617 to 0.625) | 0.2294 (0.2280 to 0.2309) | 0.618 | 0.625 | 0.905 | 0.739 | 0.010 |
| Logistic regression | 0.728 (0.724 to 0.731) | 0.2043 (0.2027 to 0.2063) | 0.681 | 0.720 | 0.764 | 0.742 | 0.006 |
| Random Forest | 0.714 (0.710 to 0.717) | 0.2130 (0.2115 to 0.2147) | 0.657 | 0.659 | 0.887 | 0.756 | 0.062 |
| XGBoost | 0.732 (0.728 to 0.735) | 0.2029 (0.2013 to 0.2048) | 0.685 | 0.719 | 0.775 | 0.746 | 0.008 |
| Random Forest, no direction rule | 0.732 (0.729 to 0.735) | 0.2027 (0.2011 to 0.2047) | 0.684 | 0.719 | 0.774 | 0.746 | 0.004 |
| XGBoost, no direction rule | 0.733 (0.729 to 0.736) | 0.2027 (0.2011 to 0.2045) | 0.684 | 0.720 | 0.773 | 0.745 | 0.004 |
| Chosen, calibrated | 0.732 (0.728 to 0.735) | 0.2029 (0.2013 to 0.2048) | 0.684 | 0.711 | 0.797 | 0.751 | 0.007 |

**Chosen: XGBoost**, by its Brier score on validation students. A simpler model is taken when
the difference could be chance. The models must follow one rule: more right answers never lower the
prediction, and a harder question never raises it. The last rows of the table show what the rule costs.

Confusion matrix of the chosen model at 50%: 88,931 right answers predicted right, 38,738 wrong ones
predicted wrong, 36,202 wrong ones predicted right, 22,709 right ones predicted wrong.

![Calibration](mastery-v1-calibration.png)

### Settings that were tried

| Model | Settings | Brier score on validation |
| --- | --- | --- |
| Logistic regression | C 0.01 | 0.20518 |
| Logistic regression | C 1.0 | 0.20518 |
| Random Forest | min_samples_leaf 30, trees 150 | 0.21387 |
| Random Forest | min_samples_leaf 100, trees 150 | 0.21319 |
| XGBoost | max_depth 3, trees 276 | 0.20407 |
| XGBoost | max_depth 5, trees 120 | 0.20380 |
| XGBoost | max_depth 7, trees 83 | 0.20368 |

## What the model depends on

![Importance](mastery-v1-importance.png)

| Experiment | Test answers | ROC-AUC | Brier score |
| --- | --- | --- | --- |
| All inputs | 186,580 | 0.732 | 0.2029 |
| Without question level | 186,580 | 0.646 | 0.2242 |
| Without this student's history | 186,580 | 0.690 | 0.2119 |
| Without the history on the topic | 186,580 | 0.731 | 0.2033 |
| Trained on earlier dates, tested on new students later | 52,392 | 0.710 | 0.2108 |

The history on the topic adds little: 0.732 with it and
0.731 without it. Half of the test answers are
the first on their topic, so there is often no such history. Overall ability and the level of the
question decide most of a prediction. Two topics of one student therefore get similar predictions
until there are several answers on each.

## Where it is wrong

The spread is how far students really are from their prediction, after taking away the part that is
chance. It is measured on validation students and sets the range that the app shows. The last column
repeats it on test students as a check.

| Earlier answers on the topic | Test answers | ROC-AUC | Brier score | Spread | Spread on test |
| --- | --- | --- | --- | --- | --- |
| 0 | 93,732 | 0.723 | 0.2105 | 0.098 | 0.091 |
| 1 to 2 | 57,953 | 0.734 | 0.1983 | 0.091 | 0.087 |
| 3 to 4 | 18,370 | 0.723 | 0.1913 | 0.096 | 0.082 |
| 5 to 9 | 12,707 | 0.724 | 0.1894 | 0.073 | 0.082 |
| 10 or more | 3,818 | 0.729 | 0.1859 | 0.072 | 0.026 |

## A different population

XES3G5M (Liu et al., 2023): school mathematics in China, 1,851 students, 484,990 answers, no
response times. The model was not trained or adjusted on it. ROC-AUC 0.758, Brier score 0.1439
(always guessing that population's average gives 0.1676), calibration error 0.031.

## Limits

- No university students. EdNet users practise English for one test, so the predictions for a
  university course are a transfer that has not been measured.
- In training, a level is the measured share of wrong answers. In the app it is the level the
  question was written for, which can be wrong.
- Multiple-choice answers can be lucky guesses, in the data and in the app.
- The model knows only answers. It does not know what a student read or was taught elsewhere.
- Mastery is a chance of a right answer, not a promise of an exam mark.

Seed 20260. scikit-learn 1.10.0, xgboost-cpu 3.5.0, pandas 3.1.2, numpy 2.6.0, python 3.13.18.
