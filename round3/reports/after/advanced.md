# 评测报告

- 服务地址：`http://127.0.0.1:8061`
- 题库：`D:\code\moneki-intern-takehome\round3\questions\advanced.jsonl`
- 生成时间：2026-12-11 15:48:02
- 知识库：载入 12 份文档（用于 quote 逐字校验）

## 总分

**8.00 / 8.00（100.0%）**，8 题全绿 / 共 8 题。

每题耗时：中位数 0.01 秒，最大 0.03 秒，合计 0.1 秒。

## 分类别

| 类别 | 得分 | 满分 | 比例 | 全绿题数 |
|---|---|---|---|---|
| 指标接口（`metrics`） | 3.00 | 3.00 | 100.0% | 3 / 3 |
| 检索质量（`retrieval`） | 4.00 | 4.00 | 100.0% | 4 / 4 |
| 健康检查（`health`） | 1.00 | 1.00 | 100.0% | 1 / 1 |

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
| X01 | metrics | 1.00 | 1.00 | 0.01 |
| X02 | metrics | 1.00 | 1.00 | 0.01 |
| X03 | metrics | 1.00 | 1.00 | 0.02 |
| X04 | health | 1.00 | 1.00 | 0.02 |
| X05 | retrieval | 1.00 | 1.00 | 0.02 |
| X06 | retrieval | 1.00 | 1.00 | 0.01 |
| X07 | retrieval | 1.00 | 1.00 | 0.00 |
| X08 | retrieval | 1.00 | 1.00 | 0.03 |
