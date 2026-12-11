# 评测报告

- 服务地址：`http://127.0.0.1:8031`
- 题库：`D:\code\moneki-intern-takehome\round3\questions\extra.jsonl`
- 生成时间：2026-12-11 14:24:38
- 知识库：载入 12 份文档（用于 quote 逐字校验）

## 总分

**5.00 / 5.00（100.0%）**，5 题全绿 / 共 5 题。

每题耗时：中位数 0.02 秒，最大 0.03 秒，合计 0.1 秒。

## 分类别

| 类别 | 得分 | 满分 | 比例 | 全绿题数 |
|---|---|---|---|---|
| 指标接口（`metrics`） | 2.00 | 2.00 | 100.0% | 2 / 2 |
| 检索质量（`retrieval`） | 3.00 | 3.00 | 100.0% | 3 / 3 |

## `/api/health` 快照

```json
{
  "status": "ok",
  "llm_mode": "mock",
  "kb_docs": 12,
  "kb_chunks": 19,
  "valid_sales_rows": 1023,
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
      "2b_zero_amount": 5,
      "3_qty_le_zero": 1,
      "4_store_not_in_stores": 1,
      "5_product_not_in_products": 1,
      "6_duplicate_row": 12,
      "note_unparseable_amount": 0
    },
    "kept_rows": 1023,
    "kept_sales_rows": 981,
    "kept_refund_rows": 42
  },
  "index_key": "5d798c03749d",
  "kb_warnings": [
    "KB-174_退款政策补充说明.md：文件头写的是 KB-147，按契约以文件名编号 KB-174 为准",
    "跳过没有 KB 编号的文件：README.md"
  ]
}
```

## 没通过的题（0 道）

没有。

## 全部题目

| 题号 | 类别 | 得分 | 满分 | 耗时（秒） |
|---|---|---|---|---|
| E01 | metrics | 1.00 | 1.00 | 0.02 |
| E02 | metrics | 1.00 | 1.00 | 0.00 |
| E03 | retrieval | 1.00 | 1.00 | 0.03 |
| E04 | retrieval | 1.00 | 1.00 | 0.02 |
| E05 | retrieval | 1.00 | 1.00 | 0.02 |
