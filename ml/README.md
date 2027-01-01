# Prediction model

A separate service that estimates the chance that a student answers a question on a topic right. The main app sends it answers without a name or an ID of the student. It stores nothing.

| Report | Content |
| --- | --- |
| [Mastery model](reports/mastery-v2.md) | Three models compared, the one that was chosen, and its limits |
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
uv run python -m training.difficulty
```

Training takes about 10 minutes on 4 processors. It needs no graphics card and costs nothing. The same data and seed give the same model.

A finished training writes `models/<name>`, its report, and `models/active`, which names the model that the service loads. To go back, change the name in that file. The service refuses to start if a model file differs from the one that was tested.

## Why public data

The app has no answers of its own yet, so the model learned from public ones: [XES3G5M](https://github.com/ai4ed/XES3G5M), school mathematics, under the MIT licence. **It may be used in a paid app.** The first version, `mastery-v1`, learned from EdNet, whose licence (CC BY-NC 4.0) forbids that, so its files were removed. Its [report](reports/mastery-v1.md) is kept for comparison. ASSISTments, named in the design, could not be downloaded here and may not be redistributed.

DBE-KT22, a university database course, is used only to measure the finished model. Its own terms could not be read from here, so nothing is learned from it and it is not part of the app. The difficulty classifiers learned from RACE, which is meant for research, and the app does not use them.

Answers of this app's students are copied to `training_interactions` only if the student allows it in the profile. Withdrawing deletes the copies. Train on them once about 200 students and 20,000 answers are there.
