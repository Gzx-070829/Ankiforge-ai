# Machine learning study map

Learning objective: explain supervised learning, recall the loss formula, compare validation strategies, and avoid leakage traps on an exam.

## Definition

Supervised learning is a method that estimates a mapping from observed inputs to labeled targets using examples supplied during training.

## Prediction rule

A linear model predicts a score from a weighted sum of features and an intercept. The model output is interpreted according to the task: a real value for regression or a class score for classification.

## Loss formula

For $n$ regression examples, mean squared error is

$$\operatorname{MSE} = \frac{1}{n}\sum_{i=1}^{n}(y_i - \hat{y}_i)^2.$$

The formula penalizes larger residuals more strongly because each residual is squared.

## Optimization mechanism

Gradient descent reduces the training objective because each update moves parameters opposite the local gradient. The learning rate controls the step size; a rate that is too large can overshoot, whereas a rate that is too small can make progress slow. This mechanism connects the geometry of the objective to the observed optimization trajectory.

## Train and validation comparison

Unlike the training set, the validation set is not used to fit model parameters. It supports model selection on a shared metric, whereas the held-out test set is reserved for the final estimate. Reusing the test set for repeated choices weakens that estimate.

## Evaluation process

First split examples by the unit that must remain independent. Then fit preprocessing on the training partition. Next train candidate models and compare them on validation data. Finally evaluate the selected procedure once on the held-out test partition.

## Bias and variance relationship

High bias can cause underfitting because the model cannot represent the relevant relationship. High variance can cause overfitting because the fitted rule responds too strongly to accidental details in the training sample. Regularization changes this balance by constraining model flexibility.

## Generalization mechanism

Generalization depends on more than training accuracy. Representative data, an appropriate hypothesis class, and a leakage-free evaluation design jointly determine whether performance transfers to new observations. A distribution shift can break this relationship even when the original test result was sound.

## Common mistake and exam trap

Common mistake: fitting a scaler before the train-validation split leaks validation statistics into training. The exam trap is to describe this as harmless preprocessing; the correct recall point is that every learned preprocessing parameter belongs inside the training fold.

## Classification threshold

A probability threshold converts scores into class decisions. Raising the threshold usually reduces predicted positives; the effect on precision and recall depends on the score distribution and the chosen positive class.

## Confusion matrix table

| Actual / predicted | Positive | Negative |
| --- | --- | --- |
| Positive | true positive | false negative |
| Negative | false positive | true negative |

## Reproducible code

```python
from sklearn.model_selection import train_test_split

X_train, X_test, y_train, y_test = train_test_split(
    features, targets, test_size=0.2, random_state=42
)
```

The fixed random state makes this sanitized example reproducible; it does not make one split universally representative.

## Historical note

Historically, the term perceptron named an early linear classification algorithm. This context is optional detail rather than a substitute for the model assumptions or evaluation rules.
