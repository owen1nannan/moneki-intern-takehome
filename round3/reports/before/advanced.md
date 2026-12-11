# 评测报告

- 服务地址：`http://127.0.0.1:8032`
- 题库：`D:\code\moneki-intern-takehome\round3\questions\advanced.jsonl`
- 生成时间：2026-12-11 14:22:58
- 知识库：载入 12 份文档（用于 quote 逐字校验）

## 总分

**0.00 / 8.00（0.0%）**，0 题全绿 / 共 8 题。

每题耗时：中位数 0.01 秒，最大 0.03 秒，合计 0.1 秒。

## 分类别

| 类别 | 得分 | 满分 | 比例 | 全绿题数 |
|---|---|---|---|---|
| 指标接口（`metrics`） | 0.00 | 3.00 | 0.0% | 0 / 3 |
| 检索质量（`retrieval`） | 0.00 | 4.00 | 0.0% | 0 / 4 |
| 健康检查（`health`） | 0.00 | 1.00 | 0.0% | 0 / 1 |

## `/api/health` 快照

```json
{
  "status": "ok",
  "llm_mode": "mock",
  "kb_docs": 11,
  "kb_chunks": 17,
  "valid_sales_rows": 1028,
  "today": "2026-09-01",
  "data_period": {
    "start": "2026-06-01",
    "end": "2026-08-31"
  },
  "cleaning_report": {
    "raw_rows": 1045,
    "removed": {
      "1_unparseable_date": 1,
      "2_empty_amount": 1,
      "3_qty_le_zero": 1,
      "4_store_not_in_stores": 1,
      "5_product_not_in_products": 1,
      "6_duplicate_row": 12,
      "note_unparseable_amount": 0
    },
    "kept_rows": 1028,
    "kept_sales_rows": 986,
    "kept_refund_rows": 42
  },
  "index_key": "18c7e0b9c844",
  "kb_warnings": [
    "跳过没有 KB 编号的文件：README.md",
    "doc_id 重复：KB-147 同时出现在 KB-174_退款政策补充说明.md 与 KB-147_供应商名录.md"
  ]
}
```

## 没通过的题（8 道）

### X01（metrics，0.00 / 1.00 分）

- 第 1 轮（未通过）：GET /api/metrics/summary
  - 回答：{"start": "2026-07-05", "end": "2026-07-10", "store_id": null, "product_id": null, "net_revenue": 1446.85, "refund_amount": 143.0, "orders": 60, "aov": 24.11, "qty": 112}
  - ❌ `expect.aov`：aov 差了 -1.73（容差 0.01）
    - 期望：25.84
    - 实际：24.11
  - ❌ `expect.orders`：orders 差了 4.00（容差 0.0）
    - 期望：56
    - 实际：60
  - ❌ `expect.qty`：qty 差了 6.00（容差 0.0）
    - 期望：106
    - 实际：112

### X02（metrics，0.00 / 1.00 分）

- 第 1 轮（未通过）：GET /api/metrics/summary
  - 回答：{"start": "2026-07-06", "end": "2026-07-06", "store_id": null, "product_id": null, "net_revenue": 0.0, "refund_amount": 0.0, "orders": 3, "aov": 0.0, "qty": 4}
  - ❌ `expect.aov`：aov 应为 null
    - 期望：null
    - 实际：0.0
  - ❌ `expect.orders`：orders 差了 3.00（容差 0.0）
    - 期望：0
    - 实际：3
  - ❌ `expect.qty`：qty 差了 4.00（容差 0.0）
    - 期望：0
    - 实际：4

### X03（metrics，0.00 / 1.00 分）

- 第 1 轮（未通过）：GET /api/metrics/daily
  - 回答：{"days": [{"date": "2026-07-06", "net_revenue": 0.0, "orders": 3, "aov": 0.0}, {"date": "2026-07-07", "net_revenue": 214.0, "orders": 11, "aov": 19.45}, {"date": "2026-07-08", "net_revenue": -30.0, "orders": 0, "aov": null}]}
  - ❌ `expect_days`：2026-07-06：aov 应为 null（期望 None，实际 0.0）
    - 期望：3 天逐日核对
    - 实际：2026-07-06：aov 应为 null（期望 None，实际 0.0）；2026-07-06：orders 差了 3.00（容差 0.0）（期望 0，实际 3）

### X04（health，0.00 / 1.00 分）

- 第 1 轮（未通过）：GET /api/health
  - 回答：{"status": "ok", "llm_mode": "mock", "kb_docs": 11, "kb_chunks": 17, "valid_sales_rows": 1028, "today": "2026-09-01", "data_period": {"start": "2026-06-01", "end": "2026-08-31"}, "cleaning_report": {"raw_rows": 1045, "removed": {"1_unparseable_date": 1, "2_empty_amount": 1, "3_qty_le_zero": 1, "4_st…
  - ❌ `expect.kb_docs`：kb_docs 差了 -1.00（容差 0.0）
    - 期望：12
    - 实际：11
  - ❌ `expect.valid_sales_rows`：valid_sales_rows 差了 5.00（容差 0.0）
    - 期望：1023
    - 实际：1028

### X05（retrieval，0.00 / 1.00 分）

- 第 1 轮（未通过）：外卖订单的退款申请要先核对什么
  - 回答：["KB-147", "KB-143", "KB-101", "KB-162", "KB-152"]
  - ❌ `gold_all`：top-5 里缺少 KB-174
    - 期望：["KB-174"]
    - 实际：["KB-147", "KB-143", "KB-101", "KB-162", "KB-152"]

### X06（retrieval，0.00 / 1.00 分）

- 第 1 轮（未通过）：2026年5月的时候外卖订单的退款期限是多久
  - 回答：["KB-147", "KB-143", "KB-101", "KB-162", "KB-152"]
  - ❌ `gold_all`：top-5 里缺少 KB-141
    - 期望：["KB-141"]
    - 实际：["KB-147", "KB-143", "KB-101", "KB-162", "KB-152"]

### X07（retrieval，0.00 / 1.00 分）

- 第 1 轮（未通过）：2026年6月的时候充500送多少
  - 回答：["KB-152", "KB-101", "KB-162", "KB-147", "KB-143"]
  - ❌ `gold_all`：top-5 里缺少 KB-151
    - 期望：["KB-151"]
    - 实际：["KB-152", "KB-101", "KB-162", "KB-147", "KB-143"]

### X08（retrieval，0.00 / 1.00 分）

- 第 1 轮（未通过）：今年7月的时候外卖订单多久内可以退款
  - 回答：["KB-143", "KB-147", "KB-101", "KB-161", "KB-162"]
  - ❌ `gold_all`：top-5 里缺少 KB-142
    - 期望：["KB-142"]
    - 实际：["KB-143", "KB-147", "KB-101", "KB-161", "KB-162"]

## 全部题目

| 题号 | 类别 | 得分 | 满分 | 耗时（秒） |
|---|---|---|---|---|
| X01 | metrics | 0.00 | 1.00 | 0.00 |
| X02 | metrics | 0.00 | 1.00 | 0.02 |
| X03 | metrics | 0.00 | 1.00 | 0.01 |
| X04 | health | 0.00 | 1.00 | 0.02 |
| X05 | retrieval | 0.00 | 1.00 | 0.00 |
| X06 | retrieval | 0.00 | 1.00 | 0.03 |
| X07 | retrieval | 0.00 | 1.00 | 0.00 |
| X08 | retrieval | 0.00 | 1.00 | 0.03 |
