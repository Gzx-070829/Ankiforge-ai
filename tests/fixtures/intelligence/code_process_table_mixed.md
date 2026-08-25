# 数据处理工作流 / Data workflow

学习目标 Learning objective: understand the ordered cleaning process, the source table relationships, and the code boundary.

## Slide 1 — 输入 / Input

原始记录 raw records contain an identifier, a timestamp, and a numeric value. The identifier is a key, not a measurement.

## Slide 2 — 步骤 / Process

First validate the required columns. Then normalize timestamps. Next reject rows whose identifiers are empty. Finally aggregate values by identifier.

## Slide 3 — 对比 / Comparison

Unlike validation, normalization changes representation without deciding whether the record is acceptable. 验证 validation protects the boundary, whereas normalization standardizes accepted values.

## Slide 4 — 表格 / Table

| Field 字段 | Meaning 含义 | Rule 规则 |
| --- | --- | --- |
| `record_id` | stable key 稳定键 | must not be empty |
| `observed_at` | event time 事件时间 | convert to UTC |
| `value` | measurement 测量值 | finite number |

## Slide 5 — 代码 / Code

```python
def normalize(record):
    if not record["record_id"]:
        raise ValueError("record_id is required")
    return {**record, "observed_at": to_utc(record["observed_at"])}
```

## Slide 6 — 常见错误 / Common mistake

常见错误 Common mistake: aggregating before identifier validation can merge invalid records into a misleading total.
