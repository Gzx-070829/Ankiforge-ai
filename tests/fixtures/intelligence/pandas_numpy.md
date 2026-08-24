# Pandas and NumPy essentials

Learning objective: distinguish labeled tabular operations from dense numerical array operations.

## Pandas definition

A Pandas DataFrame is a two-dimensional labeled table whose rows and columns have explicit indexes.

## NumPy definition

A NumPy ndarray is a homogeneous multidimensional array designed for vectorized numerical computation.

## Comparison

Unlike a DataFrame, an ndarray does not attach a separate label to every row and column by default.

## Formula

The standardized value is

$$z = \frac{x - \mu}{\sigma}$$

where $\mu$ is the sample mean and $\sigma$ is the sample standard deviation.

## Table relationship

| Operation | Pandas | NumPy |
| --- | --- | --- |
| Select a column | `frame["score"]` | `array[:, 0]` |
| Missing values | `frame.dropna()` | `array[~numpy.isnan(array)]` |
| Aggregate | `frame.groupby("team").mean()` | `array.mean(axis=0)` |

## Code example

```python
import numpy as np
import pandas as pd

frame = pd.DataFrame({"team": ["A", "B"], "score": [3.0, 5.0]})
centered = frame["score"].to_numpy() - frame["score"].mean()
```

## Common mistake

Common mistake: chained Pandas indexing may operate on a temporary object, so use `.loc` for explicit assignment.

Historically, Pandas adopted labeled axes as a convenience for data analysis. This background note is optional and does not replace the operational distinctions above.
