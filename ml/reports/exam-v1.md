# Exam model: exam-v1

This file is written by `python -m training.exam`. Every number comes from that run.

The model predicts the mark of the final exam from the quizzes and assignments before it. The app
uses it on the page Marks and grade.

## Data

Real marks of the [Open University](https://github.com/jakubkuzilek/oulad) in the United Kingdom
(OULAD: Kuzilek, Hlosta and Zdrahal, 2017), under CC BY 4.0, which allows commercial use. Exam marks
are published for two of its courses, both in science and technology: 4,959 exams of
4,633 students. A student is in one group only: 3,270 to train,
474 to choose, 889 to test. For each exam there is one row
after every mark from the second on, 32,839 in all, and every exam counts the same.

## Comparison on test students

At every moment before the exam:

| | Mean error, in points of 100 | R² | Within 10 points |
| --- | --- | --- | --- |
| Always the average exam mark | 17.4 | -0.00 | 32% |
| The student's average so far | 17.8 | -0.31 | 40% |
| Linear regression | 14.2 | 0.29 | 40% |
| Random Forest | 12.8 | 0.41 | 46% |
| XGBoost | 12.3 | 0.43 | 49% |

When about half of the work is marked:

| | Mean error, in points of 100 | R² | Within 10 points |
| --- | --- | --- | --- |
| Always the average exam mark | 17.3 | -0.00 | 32% |
| The student's average so far | 17.7 | -0.30 | 40% |
| Linear regression | 14.0 | 0.29 | 40% |
| Random Forest | 12.6 | 0.42 | 48% |
| XGBoost | 12.2 | 0.44 | 49% |

When all work before the exam is marked:

| | Mean error, in points of 100 | R² | Within 10 points |
| --- | --- | --- | --- |
| Always the average exam mark | 17.2 | -0.00 | 32% |
| The student's average so far | 15.1 | -0.03 | 47% |
| Linear regression | 13.8 | 0.32 | 40% |
| Random Forest | 12.5 | 0.42 | 47% |
| XGBoost | 12.2 | 0.43 | 48% |

"The student's average so far" is what one would guess without a model. On validation students the
chosen depth of the trees was 4. A better mark can never lower the prediction.

The inputs are the average so far, the lowest and the highest mark, and how much of the work is marked.
A first version also knew which marks were quizzes and which were assignments. It was 0.7 points better
on these test students, and worse than a plain average on the course DDD when that was left out. So this
was removed. The choice used both courses, so the table below may look slightly too good.

## A course it never saw

This is the situation in the app. The model was trained without the course and then tested on it.
The numbers are mean errors in points.

| Course left out | Students | Model | Average so far | Always the average exam mark |
| --- | --- | --- | --- | --- |
| CCC | 1,915 | 15.8 | 21.7 | 20.2 |
| DDD | 3,040 | 13.0 | 16.1 | 16.0 |

The range that the app shows is 1.9 points wider on each side than the model alone would say,
so that 80% of the students of a left-out course are inside. On test students of the same courses
85% are inside.

## Limits

- It learned from two courses of one university in the United Kingdom. Exams and marking elsewhere differ.
- Only students who sat the exam are in the data. It says nothing about the risk of giving up.
- The data has no midterm exams. In the app a midterm counts as one more mark.
- A prediction is a likely mark and not a promise. The range matters more than the number.
