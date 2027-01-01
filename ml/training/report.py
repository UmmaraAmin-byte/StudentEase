"""Write the evaluation report from the saved numbers. Every number comes from the run.

python -m training.report mastery-v2    write it again without training
"""

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

REPORTS = Path(__file__).parents[1] / "reports"
INK, LINE, GREY = "#17324d", "#1d5ba8", "#8a97a6"


def write(report: dict) -> None:
    _pictures(report)
    chosen = report["test"]["Chosen, calibrated"]
    sizes = report["sizes"]
    rows = "\n".join(
        f"| {name} | {r['roc_auc']:.3f} ({r['ranges']['roc_auc'][0]:.3f} to "
        f"{r['ranges']['roc_auc'][1]:.3f}) | {r['brier']:.4f} ({r['ranges']['brier'][0]:.4f} to "
        f"{r['ranges']['brier'][1]:.4f}) | {r['accuracy']:.3f} | {r['precision']:.3f} | "
        f"{r['recall']:.3f} | {r['f1']:.3f} | {r['calibration_error']:.3f} |"
        for name, r in report["test"].items()
    )
    (tn, fp), (fn, tp) = chosen["confusion"]
    tried = "\n".join(
        f"| {t['model']} | {', '.join(f'{k} {v}' for k, v in t['settings'].items())} | "
        f"{t['validation_brier']:.5f} |"
        for t in report["tried"]
    )
    experiments = "\n".join(
        f"| {n} | {e['answers']:,} | {e['roc_auc']:.3f} | {e['brier']:.4f} |"
        for n, e in report["experiments"].items()
    )
    lows = [e["from"] for e in report["by_evidence"]]
    names = [f"{a} to {b - 1}" if b - a > 1 else str(a) for a, b in zip(lows, lows[1:])]  # noqa: B905
    names.append(f"{lows[-1]} or more")
    evidence = "\n".join(
        f"| {n} | {e['answers']:,} | {e['roc_auc']:.3f} | {e['brier']:.4f} | "
        f"{report['spread_validation'][str(e['from'])]['spread']:.3f} | "
        f"{report['spread_test'][str(e['from'])]['spread']:.3f} |"
        for n, e in zip(names, report["by_evidence"], strict=True)
    )
    other = report["other_population"]
    elsewhere = "\n".join(
        f"| {n} | {other['spread'][str(low)]['spread']:.3f} | {other['spread'][str(low)]['bias']:+.3f} |"
        for n, low in zip(names, lows, strict=True)
        if str(low) in other["spread"]
    )
    text = f"""# Mastery model: {report["name"]}

This file is written by `python -m training.train`. Every number comes from that run.

The model predicts whether a student will answer their next question on a topic right. The app
uses it as mastery: the chance of answering a medium question on the topic today.

## Data

XES3G5M (Liu et al., 2023), school mathematics in China, under the
[MIT licence](https://github.com/ai4ed/XES3G5M/blob/main/LICENSE), which allows commercial use. We take
{report["data"]["students"]:,} of its 18,066 students, drawn at random, the first answer to each question, and at most
{report["data"]["most_answers"]} answers per student. It has no response times, so the model does not use the pace of a student.

| Group | Students | Answers |
| --- | --- | --- |
| Train | {sizes["train"]["students"]:,} | {sizes["train"]["answers"]:,} |
| Validation | {sizes["validation"]["students"]:,} | {sizes["validation"]["answers"]:,} |
| Test | {sizes["test"]["students"]:,} | {sizes["test"]["answers"]:,} |

A student is in one group only. Inputs use earlier answers only, and questions shown together do
not see each other's result. The levels of the questions come from training students only. Half of
the validation students chose the model and the other half calibrated it. The test students were
used once, after that.

## Comparison on test students

Ranges are 95%, from resampling students {200} times.

| Model | ROC-AUC | Brier score (lower is better) | Accuracy | Precision | Recall | F1 | Calibration error |
| --- | --- | --- | --- | --- | --- | --- | --- |
{rows}

**Chosen: {report["chosen"]}**, by its Brier score on validation students. A simpler model is taken when
the difference could be chance. The models must follow one rule: more right answers never lower the
prediction, and a harder question never raises it. The last rows of the table show what the rule costs.

Confusion matrix of the chosen model at 50%: {tp:,} right answers predicted right, {tn:,} wrong ones
predicted wrong, {fp:,} wrong ones predicted right, {fn:,} right ones predicted wrong.

![Calibration]({report["name"]}-calibration.png)

### Settings that were tried

| Model | Settings | Brier score on validation |
| --- | --- | --- |
{tried}

## What the model depends on

![Importance]({report["name"]}-importance.png)

| Experiment | Test answers | ROC-AUC | Brier score |
| --- | --- | --- | --- |
{experiments}

The history on the topic adds little: {report["experiments"]["All inputs"]["roc_auc"]:.3f} with it and
{report["experiments"]["Without the history on the topic"]["roc_auc"]:.3f} without it. Half of the test answers are
the first on their topic, so there is often no such history. Overall ability and the level of the
question decide most of a prediction. Two topics of one student therefore get similar predictions
until there are several answers on each.

## Where it is wrong

The spread is how far students really are from their prediction, after taking away the part that is
chance. It is measured on validation students and sets the range that the app shows. The last column
repeats it on test students as a check.

| Earlier answers on the topic | Test answers | ROC-AUC | Brier score | Spread | Spread on test |
| --- | --- | --- | --- | --- | --- |
{evidence}

## University students

DBE-KT22 (Abdelrahman et al., 2022): a database course at the Australian National University,
{other["students"]:,} students, {other["answers"]:,} answers. The teachers set the level of each question, as the question writer
does in the app. The model was not trained or adjusted on it. ROC-AUC {other["roc_auc"]:.3f}, Brier score {other["brier"]:.4f}
(always guessing these students' average gives {other["average_guess_brier"]:.4f}), calibration error {other["calibration_error"]:.3f}.

This is clearly weaker than on the school students. The model is too hopeful here: it expects
{other["average_prediction"]:.1%} right answers on average, and {other["share_right"]:.1%} were right. A simple model fitted on half of these
students with the same inputs reaches ROC-AUC {other["fitted_here"]["roc_auc"]:.3f} and Brier score {other["fitted_here"]["brier"]:.4f} on the other half, so
these inputs cannot do much better on this course, but their level can be corrected. That needs
answers from this app's own students. Until then the app says that the estimates can be too high.

| Earlier answers on the topic | Spread here | Average error, below zero is too hopeful |
| --- | --- | --- |
{elsewhere}

## Limits

- It learned from school children. The test above covers one course at one university, and its
  students chose what to practise. Other courses are not measured.
- In training, a level is the measured share of wrong answers. In the app it is the level the
  question was written for, which can be wrong.
- Multiple-choice answers can be lucky guesses, in the data and in the app.
- The model knows only answers. It does not know what a student read or was taught elsewhere.
- Mastery is a chance of a right answer, not a promise of an exam mark.

Seed {report["seed"]}. {", ".join(f"{k} {v}" for k, v in report["libraries"].items())}.
"""
    (REPORTS / f"{report['name']}.md").write_text(text)


def _pictures(report: dict) -> None:
    plt.rcParams.update({"font.size": 11, "text.color": INK, "axes.labelcolor": INK})
    curve = report["curve"]
    figure, axes = plt.subplots(figsize=(5.5, 5), layout="constrained")
    axes.plot([0, 1], [0, 1], color=GREY, linewidth=1, linestyle="--")
    axes.plot(
        [c["predicted"] for c in curve], [c["observed"] for c in curve],
        color=LINE, linewidth=2, marker="o",
    )  # fmt: skip
    axes.set(
        xlim=(0, 1), ylim=(0, 1), xlabel="Predicted chance", ylabel="Share answered right",
        title="Predictions match what happened if they follow the dashed line",
    )  # fmt: skip
    axes.title.set_fontsize(10)
    axes.spines[["top", "right"]].set_visible(False)
    figure.savefig(REPORTS / f"{report['name']}-calibration.png", dpi=150)
    plt.close(figure)

    items = list(report["importance"].items())[::-1]
    figure, axes = plt.subplots(figsize=(7, 4), layout="constrained")
    axes.barh([k.replace("_", " ") for k, _ in items], [v for _, v in items], color=LINE)
    axes.set(xlabel="Rise of the Brier score when the input is shuffled")
    axes.spines[["top", "right"]].set_visible(False)
    figure.savefig(REPORTS / f"{report['name']}-importance.png", dpi=150)
    plt.close(figure)


if __name__ == "__main__":
    write(json.loads((REPORTS / f"{sys.argv[1]}.json").read_text()))
