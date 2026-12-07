# DEBUG_LOG

本文记录这次排查的完整过程：基线、证据、错误假设、修复顺序和最终验证。
结论先行：基线 **7.00 / 22.00**，修复后 **22.00 / 22.00**；没有修改
`eval/`、`data/`、`knowledge_base/`，也没有把任何答案、数字或文档内容写进代码。

## 1. 环境与复现命令

- 仓库：`D:\code\moneki-intern-takehome`
- 服务目录：`starter/`
- 环境：Windows，Python 3.13.9；`fastapi 0.115.6`、`uvicorn 0.32.1`、`pytest 8.3.4`
- 当前环境没有 `make` / `uv`，所以本地用等价的 `python -m` 命令；Linux/macOS 仍可用 Makefile。

```powershell
# 1) 重建清洗表与索引
cd starter
python -m kbqa.rebuild

# 2) 启动服务
python -m uvicorn kbqa.server:app --host 127.0.0.1 --port 8000

# 3) 另开一个终端，从仓库根目录跑评测
python eval/run_eval.py `
  --base-url http://127.0.0.1:8000 `
  --questions eval/public_questions.jsonl `
  --out C:\path\to\report
```

基线报告：`C:\Users\34549\AppData\Local\Temp\opencode\baseline_report\report.md`
最终报告：`C:\Users\34549\AppData\Local\Temp\opencode\final_report\report.md`

## 2. 基线结果

第一次跑通后：

| 类别 | 得分 | 全绿题数 |
|---|---:|---:|
| metrics | 2.00 / 6.00 | 2 / 6 |
| retrieval | 5.00 / 15.00 | 5 / 15 |
| health | 0.00 / 1.00 | 0 / 1 |
| **总分** | **7.00 / 22.00（31.8%）** | **7 / 22** |

基线 `/api/health`：

```json
{
  "kb_docs": 36,
  "kb_chunks": 25,
  "valid_sales_rows": 17839
}
```

失败题：M01、M02、M03、M06、R01、R02、R03、R04、R05、R08、R10、R11、R13、R15、N01。

## 3. 调试时间线

### 3.1 先读契约和口径，不先改代码

对照 `docs/API_CONTRACT.md` 和 `knowledge_base/handbook/KB-001_指标口径手册_v3.md`
确认现行口径：

- 净营业额 = 销售金额 + 退款金额（退款为负数，不剔除）。
- 退款金额 = 退款行金额的绝对值。
- 订单数 = 销售行的不同 `order_id` 数，不是明细行数。
- 销量 = 销售行 `qty` − 退款行 `qty`。
- 客单价 = 净营业额 ÷ 订单数，四舍五入 2 位。
- 清洗去重 = 规范化后所有字段完全相同的行才去重。

KB-002 是已废止的 v2，里面“退款不计入营业额”“空金额回填”“客单价按明细行数”
都是旧口径，不能照着改。

### 3.2 独立核对 `data/pos.db`

用一个只读脚本直接查源库，不经过服务代码：

- 原始 `sales`：18,506 行。
- 日期格式：`YYYY-MM-DD`、`YYYY/M/D`、`DD-MM-YYYY` 三种；其中日在前格式包含
  “日 > 12”的样本，确认解析方向不能反。
- 金额：有 `¥` 前缀、空金额、负金额退款。
- 正确清洗结果：
  - 坏日期 8
  - 空金额 150
  - `qty <= 0` 30
  - 脏门店 10
  - 脏商品 40
  - 完全重复行 100
  - **保留 18,168 行 = 18,086 销售 + 82 退款**

旧代码实际清洗结果：

- 重复行删了 **429** 条（正确应为 100 条）。
- 保留 **17,839** 行 = 17,802 销售 + **37** 退款。
- 原因是 `cleaning.py` 用 `order_id` 去重：同一订单的第二个商品、以及与销售共享
  `order_id` 的退款行都被当成“重复行”删掉了。

### 3.3 指标链路

基线 M01/M02/M03 的期望与实际：

| 题号 | 字段 | 期望 | 实际 |
|---|---|---:|---:|
| M01 | net_revenue | 157,717.00 | 156,082.00 |
| M01 | refund_amount | 711.00 | 0.00 |
| M01 | orders | 4,286 | 4,279 |
| M01 | qty | 6,572 | 6,500 |
| M02 | net_revenue | 41,098.00 | 40,643.00 |
| M02 | refund_amount | 214.00 | 0.00 |
| M02 | orders | 883 | 882 |
| M02 | qty | 1,333 | 1,319 |
| M03 | net_revenue | 11,072.00 | 10,976.00 |
| M03 | orders | 463 | 457 |
| M03 | qty | 692 | 686 |

`tools.query_metrics` 有三个问题叠加：

1. `WHERE ... AND is_refund = 0` 直接排掉退款行。
2. `refund_amount` 位置写死 `0`。
3. `COUNT(*)` 把明细行数当订单数，销量也只算销售行。

### 3.4 M06 的错误假设（重要）

一开始怀疑 `/api/metrics/daily` 的 SQL 写错了。实际检查 `tools.py:116-145`：

- 它已经 `SUM(amount_cents)`，退款行的负金额会自然进入净营业额。
- 它已经用 `COUNT(DISTINCT CASE WHEN is_refund=0 THEN order_id END)` 算订单数。

M06 的失败明细也支持这个判断：2026-06-12 的 `orders` 是对的，只有
`net_revenue` 和 `aov` 少了 22.00。也就是说，daily 聚合本身没错，是 cleaning
把当天一条退款行删掉了。

所以 **没有改 daily SQL**，只修 cleaning 和 summary。这个错误假设保留在这里，
避免下次又把 daily 改坏。

### 3.5 检索链路

基线检索的失败不是单点问题，而是四层叠加：

1. **旧缓存**：仓库提交的 `starter/.cache/index.json` 只有 25 篇文档 / 25 个片段。
   `make rebuild` 也打印 “25 篇文档，25 个片段”，因为它复用了缓存。
2. **loader 只收 md**：知识库实际有 35 篇（32 md + 2 txt + 1 html），
   `KB-022`、`KB-061`、`KB-062` 根本没进索引。
3. **index 每篇只留一个 chunk**：`list({chunk.doc_id: chunk ...})` 把长文档的后半段
   全丢了。绕过缓存直接 `build_index` 也只有 32 篇 / 32 个片段。
4. **tokenizer 按空白切**：中文整句变成一个 token，BM25 基本撞不上。
   在临时副本里对比了 `bigram`、`unigram+bigram`、`unigram` 三种切法，
   最终选 CJK 二元组：不依赖词典，能保留“净营/营业/业额”这类搭配，
   公开检索题全部通过。

修复后索引：**35 篇 / 186 个片段**。

### 3.6 缓存和健康检查

- `index.content_key` 原来只哈希 `INDEX_VERSION|CHUNKER_VERSION|TOKENIZER_VERSION`，
  不看知识库内容，所以换了 KB 也会命中旧缓存。
- `rebuild.py` 调用 `load_index` 时没有传 `rebuild=True`，所以“重建”也可能不重建。
- `service.health()` 的 `kb_docs` 统计的是 `knowledge_base/` 下所有文件数，
  得到 36（35 篇文档 + `README.md`），契约要求实际进入索引的 35。

### 3.7 为什么原有测试是绿的

`starter/tests/conftest.py` 把 `Retriever.search` 整个替换成固定返回 `KB-013`。
17 个测试只验证“接口 200、字段存在”，从来没有跑真实检索，所以检索、缓存、
txt/html、中文分词的问题都被掩盖了。

新增 `tests/test_regressions.py` 后，先在旧代码上跑：

```text
10 failed
```

失败项正好覆盖：完整行去重、退款指标、daily、txt/html、全部 chunk、缓存失效、
中文分词、真实检索、health 计数、retriever 补位、rebuild 强制重建。

在补测试的过程中还发现一个测试基础设施问题：最初把假检索 patch 在
`Retriever` 类上，session 级 fixture 会让假结果泄漏到后面的真实检索测试，导致
真实检索测试拿到 `KB-013`。后来改成只替换冒烟测试 Service 实例的
`service.retriever.search`，类方法保持原样。

### 3.8 修复顺序

按“一个根因一个提交”推进：

1. `5060edb` test: 新增回归测试（旧代码 10 红）
2. `c479f23` fix(cleaning): 完整行去重
3. `2d6cd93` fix(metrics): 退款感知的 summary
4. `1ba1c46` fix(loader): 支持 txt/html
5. `9e2ce2f` fix(tokenizer): CJK 二元组
6. `7cd547f` fix(index): 保留全部 chunk + 内容感知缓存
7. `62f7da7` fix(rebuild): 强制重建索引
8. `acae743` fix(health): 按索引文档数计数
9. `a46e4eb` fix(retriever): top_k 优先不同文档
10. `38348ce` chore: 取消跟踪 `.cache/index.json`
11. `d9b2a74` test: 假检索只作用于冒烟测试实例

每一步只跑对应回归测试，最后跑全量。

## 4. 根因与修复对照

| # | 文件 | 根因 | 修复 |
|---|---|---|---|
| 1 | `kbqa/cleaning.py` | 按 `order_id` 去重 | 用七个规范化字段的完整 key 去重 |
| 2 | `kbqa/tools.py` | summary 排除退款、退款金额写死、`COUNT(*)`、销量只算销售 | 按 KB-001 v3 重写聚合 SQL；daily 不动 |
| 3 | `kbqa/loader.py` | 只接受 `.md` / `.markdown` | 增加 `.txt`、`.html`、`.htm` |
| 4 | `kbqa/tokenizer.py` | 中文按空白切词 | CJK 二元组 + ASCII/数字词；`tokenizer-3` |
| 5 | `kbqa/index.py` | 按 `doc_id` 只留一个 chunk | 保留全部 chunk；`bm25-4` |
| 6 | `kbqa/index.py` | 缓存键不看 KB 内容 | 哈希相对路径 + 文件字节 |
| 7 | `kbqa/rebuild.py` | 重建时复用旧缓存 | `load_index(..., rebuild=True)` |
| 8 | `kbqa/service.py` | `kb_docs` 数目录文件 | `len(index.docs_meta)` |
| 9 | `kbqa/retriever.py` | 补位时同一文档可占满 top_k | 先补未出现的文档，再补同文档 chunk |

## 5. 排除的错误假设

1. **“M06 是 daily SQL 错”**：不是。daily SQL 已经正确，根因是 cleaning 删了退款行。
2. **“测试全绿说明服务正确”**：不是。旧 conftest 用固定 `KB-013` 替换了真实检索。
3. **“交接文档说 95% 命中、支持 txt/html”**：与代码不一致；代码只收 md，旧缓存只有 25 篇。
4. **“退款不应计入营业额”**：这是已废止的 KB-002 v2；现行 KB-001 v3 要计入。
5. **“订单数 = 明细行数”**：同样是 v2 口径；v3 用不同销售 `order_id` 数。
6. **“按 order_id 去重”**：会把多商品订单和同订单退款误删。
7. **“只要清掉旧缓存就好了”**：不够。loader、chunk、tokenizer 都还有独立问题。

## 6. 最终验证

### 6.1 重建

```text
清洗完成：{"raw_rows": 18506, "removed": {... "6_duplicate_row": 100 ...},
          "kept_rows": 18168, "kept_sales_rows": 18086, "kept_refund_rows": 82}
索引完成：35 篇文档，186 个片段，缓存键 9f37de18a199
```

### 6.2 测试

```text
27 passed, 1 warning in 0.98s
```

### 6.3 评测

```text
metrics   6.00 / 6.00
retrieval 15.00 / 15.00
health    1.00 / 1.00
总分      22.00 / 22.00（100.0%）
```

最终 `/api/health`：

```json
{
  "status": "ok",
  "llm_mode": "mock",
  "kb_docs": 35,
  "kb_chunks": 186,
  "valid_sales_rows": 18168,
  "today": "2026-09-01",
  "data_period": {"start": "2026-05-01", "end": "2026-08-31"}
}
```

### 6.4 检索补位加固

修复前 `发票怎么开` 的 top 5 会出现 `KB-061` 三次。修复后同一查询为：

```text
KB-061, KB-053, KB-051, KB-001, KB-003
```

公开检索题仍为 15/15。

## 7. 替换 data / knowledge_base 后的行为

- 代码没有写死任何答案、数字、文档内容或本机绝对路径。
- 换数据/KB 后执行 `python -m kbqa.rebuild`（或 `make rebuild`）即可。
- 缓存键包含 KB 文件内容，即使不执行 rebuild，知识库变化也会让旧缓存失效。
- `.cache/index.json` 已取消跟踪并加入 `starter/.gitignore`；首次启动或 rebuild
  会自动生成，不再有“提交的旧缓存永远命中”的问题。
- 回归测试全部使用临时源库和临时知识库，不依赖当前这份数据的具体数字。

## 8. 变更文件

```text
starter/kbqa/cleaning.py
starter/kbqa/tools.py
starter/kbqa/loader.py
starter/kbqa/tokenizer.py
starter/kbqa/index.py
starter/kbqa/rebuild.py
starter/kbqa/service.py
starter/kbqa/retriever.py
starter/tests/conftest.py
starter/tests/test_regressions.py
starter/.gitignore
README.md
DEBUG_LOG.md
```

删除跟踪：`starter/.cache/index.json`（文件仍可在本地生成）。

## 9. 未做 / 风险

- `/api/chat`、LLM、hybrid、planner 等非评测链路没有重写；这次只修四个契约接口及其共享基础设施。
- `kb_chunks` 的具体值不在评分项里；186 是当前 KB 的真实切块数。
- 检索排序仍依赖 BM25 + 文档先验，公开题 15/15；如果后续换一套完全不同的 KB，
  建议先用新 KB 跑一遍回归测试和 `eval/run_eval.py`。
