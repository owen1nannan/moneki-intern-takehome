# 评测报告

- 服务地址：`http://127.0.0.1:8032`
- 题库：`D:\code\moneki-intern-takehome\round3\questions\base.jsonl`
- 生成时间：2026-12-11 14:23:03
- 知识库：载入 12 份文档（用于 quote 逐字校验）

## 总分

**3.00 / 6.00（50.0%）**，3 题全绿 / 共 6 题。

每题耗时：中位数 0.01 秒，最大 0.03 秒，合计 0.1 秒。

## 分类别

| 类别 | 得分 | 满分 | 比例 | 全绿题数 |
|---|---|---|---|---|
| 指标接口（`metrics`） | 0.00 | 3.00 | 0.0% | 0 / 3 |
| 检索质量（`retrieval`） | 3.00 | 3.00 | 100.0% | 3 / 3 |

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

## 没通过的题（3 道）

### B01（metrics，0.00 / 1.00 分）

- 第 1 轮（未通过）：GET /api/metrics/summary
  - 回答：{"start": "2026-07-01", "end": "2026-07-31", "store_id": null, "product_id": null, "net_revenue": 7987.45, "refund_amount": 460.1, "orders": 327, "aov": 24.43, "qty": 613}
  - ❌ `expect.aov`：aov 差了 -0.30（容差 0.01）
    - 期望：24.73
    - 实际：24.43
  - ❌ `expect.orders`：orders 差了 4.00（容差 0.0）
    - 期望：323
    - 实际：327
  - ❌ `expect.qty`：qty 差了 6.00（容差 0.0）
    - 期望：607
    - 实际：613

### B02（metrics，0.00 / 1.00 分）

- 第 1 轮（未通过）：GET /api/metrics/summary
  - 回答：{"start": "2026-07-01", "end": "2026-07-31", "store_id": "S02", "product_id": null, "net_revenue": 2274.9, "refund_amount": 156.0, "orders": 104, "aov": 21.87, "qty": 183}
  - ❌ `expect.aov`：aov 差了 -0.43（容差 0.01）
    - 期望：22.3
    - 实际：21.87
  - ❌ `expect.orders`：orders 差了 2.00（容差 0.0）
    - 期望：102
    - 实际：104
  - ❌ `expect.qty`：qty 差了 3.00（容差 0.0）
    - 期望：180
    - 实际：183

### B03（metrics，0.00 / 1.00 分）

- 第 1 轮（未通过）：GET /api/metrics/daily
  - 回答：{"days": [{"date": "2026-07-04", "net_revenue": 257.1, "orders": 14, "aov": 18.36}, {"date": "2026-07-05", "net_revenue": 502.85, "orders": 17, "aov": 29.58}, {"date": "2026-07-06", "net_revenue": 0.0, "orders": 3, "aov": 0.0}, {"date": "2026-07-07", "net_revenue": 214.0, "orders": 11, "aov": 19.45}…
  - ❌ `expect_days`：2026-07-06：aov 应为 null（期望 None，实际 0.0）
    - 期望：5 天逐日核对
    - 实际：2026-07-06：aov 应为 null（期望 None，实际 0.0）；2026-07-06：orders 差了 3.00（容差 0.0）（期望 0，实际 3）

## 全部题目

| 题号 | 类别 | 得分 | 满分 | 耗时（秒） |
|---|---|---|---|---|
| B01 | metrics | 0.00 | 1.00 | 0.02 |
| B02 | metrics | 0.00 | 1.00 | 0.01 |
| B03 | metrics | 0.00 | 1.00 | 0.00 |
| B04 | retrieval | 1.00 | 1.00 | 0.03 |
| B05 | retrieval | 1.00 | 1.00 | 0.00 |
| B06 | retrieval | 1.00 | 1.00 | 0.00 |
