# Prediction models

A separate service with two trained models. One estimates the chance that a student answers a question on a topic right, and keeps learning from the app's own students. The other predicts the mark of the final exam from the marks before it. The main app sends answers and marks without a name or an ID of the student. The service stores nothing.

| Report | Content |
| --- | --- |
| [Mastery model](reports/mastery-v2.md) | Three models compared, the one that was chosen, and its limits |
| [Learning from the app's students](reports/learning.md) | Real university students play the app's own. How much a class of 10 to 300 improves the predictions for others |
| [Exam model](reports/exam-v1.md) | The mark of the final exam, predicted from real marks of the Open University |
| [Question difficulty](reports/difficulty.md) | Classifiers of question difficulty. The app does not use them yet, and the report says why. |

## Run

```sh
uv sync
uv run uvicorn service.app:app --port 8100
uv run pytest
```

## Train again

```sh
uv run python -m training.prepare       # downloads about 60 MB once, then 30 seconds
uv run python -m training.train --name mastery-v3
uv run python -m training.learning                    # after a new mastery model, about 3 minutes
uv run python -m training.exam --name exam-v2         # 20 seconds
uv run python -m training.difficulty
```

Training takes about 10 minutes on 4 processors. It needs no graphics card and costs nothing. The same data and seed give the same model.

A finished training writes `models/<name>`, its report, and `models/active`, which names the model that the service loads. To go back, change the name in that file. The service refuses to start if a model file differs from the one that was tested.

## Why public data

The app had no answers of its own at the start, so the model learned from public ones: [XES3G5M](https://github.com/ai4ed/XES3G5M), school mathematics, under the MIT licence. **It may be used in a paid app.** The first version, `mastery-v1`, learned from EdNet, whose licence (CC BY-NC 4.0) forbids that, so its files were removed. Its [report](reports/mastery-v1.md) is kept for comparison. ASSISTments, named in the design, could not be downloaded here and may not be redistributed.

DBE-KT22, a university database course, is used only to measure the finished model. Its own terms could not be read from here, so nothing is learned from it and it is not part of the app. The difficulty classifiers learned from RACE, which is meant for research, and the app does not use them.

The exam model learned from [OULAD](https://github.com/jakubkuzilek/oulad) (Kuzilek, Hlosta and Zdrahal, 2017), under CC BY 4.0. It may be used in a paid app if the source is named, and the page Model in the app does so.

## Learning from the app's own students

1. A student allows it on the page Model or in the profile. Only then are their answers copied to `training_interactions`, without a name, a question or a text. Withdrawing deletes the copies.
2. From 20 students and 500 answers on, the worker sends them to `POST /learn`. It trains again after a tenth more, or when answers were taken back.
3. [`service/learn.py`](service/learn.py) trains small trees on top of the tested model. They also use the time of an answer, which the public data does not have. Every fifth of the students is predicted by trees that never saw them.
4. The result is used only if the error for these unseen students is smaller by more than chance (the 95% range of the gain is above zero). Then the estimates of all students are made again.
5. The trees are kept in the table `training_runs` of the app and sent with each request, so the service still stores nothing. Each training starts from the tested model again, which is how withdrawn answers are forgotten.

`POST /learn/practice` runs the same training with an invented class. The page Model shows it, and the app never uses its result.
