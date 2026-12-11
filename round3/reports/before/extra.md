# 评测报告

- 服务地址：`http://127.0.0.1:8032`
- 题库：`D:\code\moneki-intern-takehome\round3\questions\extra.jsonl`
- 生成时间：2026-12-11 14:24:46
- 知识库：载入 12 份文档（用于 quote 逐字校验）

## 总分

**2.00 / 5.00（40.0%）**，2 题全绿 / 共 5 题。

每题耗时：中位数 0.02 秒，最大 0.02 秒，合计 0.1 秒。

## 分类别

| 类别 | 得分 | 满分 | 比例 | 全绿题数 |
|---|---|---|---|---|
| 指标接口（`metrics`） | 1.00 | 2.00 | 50.0% | 1 / 2 |
| 检索质量（`retrieval`） | 1.00 | 3.00 | 33.3% | 1 / 3 |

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

### E01（metrics，0.00 / 1.00 分）

- 第 1 轮（未通过）：GET /api/metrics/summary
  - 回答：{"start": "2026-07-06", "end": "2026-07-06", "store_id": "S02", "product_id": null, "net_revenue": 0.0, "refund_amount": 0.0, "orders": 1, "aov": 0.0, "qty": 2}
  - ❌ `expect.aov`：aov 应为 null
    - 期望：null
    - 实际：0.0
  - ❌ `expect.orders`：orders 差了 1.00（容差 0.0）
    - 期望：0
    - 实际：1
  - ❌ `expect.qty`：qty 差了 2.00（容差 0.0）
    - 期望：0
    - 实际：2

### E04（retrieval，0.00 / 1.00 分）

- 第 1 轮（未通过）：2026年5月到6月，外卖订单的退款期限变过吗
  - 回答：["KB-147", "KB-143", "KB-101", "KB-162", "KB-152"]
  - ❌ `gold_all`：top-5 里缺少 KB-141、KB-142
    - 期望：["KB-141", "KB-142"]
    - 实际：["KB-147", "KB-143", "KB-101", "KB-162", "KB-152"]

### E05（retrieval，0.00 / 1.00 分）

- 第 1 轮（未通过）：2025年的时候外卖订单的退款期限是多久
  - 回答：["KB-147", "KB-143", "KB-101", "KB-162", "KB-152"]
  - ❌ `gold_all`：top-5 里缺少 KB-141
    - 期望：["KB-141"]
    - 实际：["KB-147", "KB-143", "KB-101", "KB-162", "KB-152"]

## 全部题目

| 题号 | 类别 | 得分 | 满分 | 耗时（秒） |
|---|---|---|---|---|
| E01 | metrics | 0.00 | 1.00 | 0.02 |
| E02 | metrics | 1.00 | 1.00 | 0.01 |
| E03 | retrieval | 1.00 | 1.00 | 0.01 |
| E04 | retrieval | 0.00 | 1.00 | 0.02 |
| E05 | retrieval | 0.00 | 1.00 | 0.02 |
