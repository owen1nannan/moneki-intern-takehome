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

## 4. 逐问题记录（现象 / 假设 / 验证 / 根因 / 修复 / 回归测试）

下面每条对应一个独立根因；回归测试都在 `starter/tests/test_regressions.py`。
修复前先跑过一次全量回归，结果固定为 `10 failed`，所以每条里的“红”都来自
同一次运行；修复后再单独跑对应测试确认转绿。

### 问题 1：cleaning 按 `order_id` 去重，误删多商品行和退款行

| 项 | 内容 |
|---|---|
| 现象 | 基线 M01/M02/M03 的 `net_revenue`、`orders`、`qty` 同时偏小；`valid_sales_rows=17,839`，而独立核对应为 18,168。M06 只有 2026-06-12 的 `net_revenue`/`aov` 少 22.00，`orders` 却是对的。 |
| 假设 | 先怀疑 daily SQL 聚合写错；同时怀疑 cleaning 去重过猛、summary 排除了退款。验证后排除 daily，确认 cleaning 是根因。 |
| 验证 | 用只读脚本直查 `data/pos.db`：原始 18,506 行，正确清洗为 18,168 行（18,086 销售 + 82 退款），完全重复行只有 100 条。旧代码 `kept_rows=17,839`（17,802 + 37），`6_duplicate_row` 删了 429 条。多出来的 329 条正是同订单的第二件商品和共享订单号的退款。 |
| 根因 | `starter/kbqa/cleaning.py:143`（修复前）：`if order_id in seen`，`seen` 只存订单号，把同一订单的所有明细当成重复。 |
| 修复 | `c479f23` fix(cleaning): dedupe by the full normalized row。改为七个规范化字段组成的完整 key。 |
| 回归测试 | `test_cleaning_dedupes_full_rows_and_keeps_multi_item_orders_and_refunds`。修复前：`10 failed`，该测试在 `report.kept_rows` / `kept_refund_rows` 断言处失败（期望 4 行含 1 条退款，旧代码只剩 2 行且退款被删）。修复后：`1 passed`。 |

### 问题 2：summary 指标沿用旧口径，退款和订单数都算错

| 项 | 内容 |
|---|---|
| 现象 | M01 期望 `net_revenue=157,717.00`、`refund_amount=711.00`、`orders=4,286`、`qty=6,572`，实际 `156,082.00 / 0.00 / 4,279 / 6,500`；M02、M03 同类偏差，`aov` 也跟着错。 |
| 假设 | summary SQL 同时存在四个问题：`WHERE is_refund=0` 排掉退款、`refund_amount` 写死 0、`COUNT(*)` 把明细行当订单、销量只加销售行。M06 一开始也怀疑是 daily，但 daily 的 `orders` 正确、只少退款金额，说明 daily 聚合没错，是输入少了退款行。 |
| 验证 | 对照现行 KB-001 v3：净营业额 = 销售 + 退款（退款为负），订单数 = 不同销售 `order_id`，销量 = 销售 `qty` − 退款 `qty`，客单价 = 净营业额 ÷ 订单数。按此独立 SQL 重算，结果与 M01/M02/M03 期望一致；检查 `tools.py` 的 daily 查询已使用 `SUM(amount_cents)` 和 `COUNT(DISTINCT CASE WHEN is_refund=0 ...)`，确认不需要改。 |
| 根因 | `starter/kbqa/tools.py:90-97`（修复前）：`SELECT SUM(amount_cents), 0, COUNT(*), SUM(qty) ... WHERE %s AND is_refund = 0`。 |
| 修复 | `2d6cd93` fix(metrics): apply the current KB-001 refund-aware definitions。daily SQL 未改（见 3.4 的错误假设）。 |
| 回归测试 | `test_summary_and_daily_use_kb001_refund_aware_metrics`。修复前：`10 failed`，该测试在 `net_revenue == 150.0` / `refund_amount == 30.0` 处失败。修复后：`1 passed`。 |

### 问题 3：loader 只收 Markdown，txt/html 文档永远进不了索引

| 项 | 内容 |
|---|---|
| 现象 | 知识库实际 35 篇，旧索引只有 25 篇（缓存）或 32 篇（绕过缓存）；`KB-022`、`KB-061`、`KB-062` 相关检索题（如发票、FAQ）命中不到。 |
| 假设 | 一开始只怀疑旧缓存；清掉缓存后仍少 3 篇，才怀疑 loader 的文件类型过滤。 |
| 验证 | 统计 `knowledge_base/`：32 个 `.md` + 2 个 `.txt` + 1 个 `.html` = 35 篇。直接调用 `build_index` 仍只有 32 篇/32 片段；`loader.py:13` 的 `SUPPORTED_SUFFIXES` 只有 `.md`、`.markdown`，`KB-022/061/062` 在遍历时被跳过。 |
| 根因 | `starter/kbqa/loader.py:13`（修复前）：`SUPPORTED_SUFFIXES = {".md", ".markdown"}`。 |
| 修复 | `1ba1c46` fix(loader): index txt and html knowledge-base documents。增加 `.txt`、`.html`、`.htm`。 |
| 回归测试 | `test_loader_indexes_txt_and_html_documents`。修复前：`10 failed`，该测试只加载到 KB-001，`doc_id` 集合缺少 KB-002/KB-003。修复后：`1 passed`。 |

### 问题 4：tokenizer 按空白切中文，BM25 无法匹配

| 项 | 内容 |
|---|---|
| 现象 | 中文检索题大面积失败（R01/R02/R03/R04/R05/R08/R10/R11/R13/R15），英文或编号查询相对正常；真实检索测试拿到的是固定假结果 `KB-013`，不是知识库内容。 |
| 假设 | 中文没有空格，`normalise(text).split()` 把整句当成一个 token，BM25 的词项永远撞不上文档里的词。 |
| 验证 | 在临时知识库里对比三种切法：纯空白、unigram+bigram、纯 bigram。空白切法对“净营业额怎么算”只产生一个 token；bigram 产生“净营/营业/业额/额怎/怎么/么算”，能命中 KB-002 的“净营业额”。最终选 CJK bigram + ASCII/数字词，不依赖词典。 |
| 根因 | `starter/kbqa/tokenizer.py:22`（修复前）：`return normalise(text).split()`。 |
| 修复 | `9e2ce2f` fix(tokenizer): tokenize CJK text with character bigrams；`TOKENIZER_VERSION` 升到 `tokenizer-3`。 |
| 回归测试 | `test_tokenizer_splits_chinese_into_bigrams` 与 `test_real_retrieval_finds_chinese_policy_document`。修复前：前者断言 `"净营" in tokens` 失败，后者返回 `KB-013` 而不是 `KB-002`。修复后：`2 passed`。 |

### 问题 5：index 按 `doc_id` 只保留一个 chunk，长文档后半段丢失

| 项 | 内容 |
|---|---|
| 现象 | 即使绕过缓存、loader 已收 32 篇，索引仍只有 32 个片段；长文档中后段的条款检索不到。 |
| 假设 | 建索引时按 `doc_id` 做了去重，只留下每篇的第一个 chunk。 |
| 验证 | 读 `index.py:161`（修复前）：`list({chunk.doc_id: chunk for chunk in chunk_documents(documents)}.values())`。用临时长文档对比 `chunk_documents` 的片段数与 `index.chunks`，前者明显更多。 |
| 根因 | `starter/kbqa/index.py:161`（修复前）：字典键是 `doc_id`，后出现的同文档片段覆盖先出现的。 |
| 修复 | `7cd547f` fix(index): keep every chunk and bind the cache to KB contents；`INDEX_VERSION` 升到 `bm25-4`。 |
| 回归测试 | `test_index_keeps_every_chunk`。修复前：`10 failed`，该测试 `len(index.chunks) == len(expected_chunks)` 失败（索引只有 2 个，期望多于 2 个）。修复后：`1 passed`。 |

### 问题 6：索引缓存键不看知识库内容，换 KB 仍命中旧缓存

| 项 | 内容 |
|---|---|
| 现象 | 仓库提交的 `starter/.cache/index.json` 是 25 篇/25 片段；修改或新增 KB 文档后，服务仍加载旧索引。 |
| 假设 | `content_key` 只哈希三个版本号，不包含文件内容；只要版本号不变，缓存永远有效。 |
| 验证 | 读 `index.py:23-27`（修复前），确认只拼接 `INDEX_VERSION|CHUNKER_VERSION|TOKENIZER_VERSION`。在临时 KB 新增 `KB-002` 后，`content_key` 前后完全相同，`load_index` 仍只返回 KB-001。 |
| 根因 | `starter/kbqa/index.py:23-27`（修复前）：缓存键与 `kb_dir` 的实际内容无关。 |
| 修复 | `7cd547f`：缓存键加入所有支持格式文件的相对路径与字节；`38348ce` 取消跟踪 `.cache/index.json` 并加入 `.gitignore`。 |
| 回归测试 | `test_index_cache_invalidates_when_kb_content_changes`。修复前：`10 failed`，`key_before != key_after` 失败，第二次加载仍只有 KB-001。修复后：`1 passed`。 |

### 问题 7：rebuild 命令复用旧缓存，所谓“重建”可能什么都没做

| 项 | 内容 |
|---|---|
| 现象 | `python -m kbqa.rebuild` 打印成功，但仍显示 25 篇文档；服务继续用旧索引。 |
| 假设 | `rebuild.py` 调用 `load_index` 时没有强制 `rebuild=True`，缓存命中就直接返回。 |
| 验证 | 读 `rebuild.py:22`（修复前）：`index = load_index(settings.kb_dir, settings.index_path)`。用 monkeypatch 捕获调用参数，旧代码没有传 `rebuild`。 |
| 根因 | `starter/kbqa/rebuild.py:22`（修复前）：重建入口没有绕过缓存。 |
| 修复 | `62f7da7` fix(rebuild): force index regeneration in the rebuild command。 |
| 回归测试 | `test_rebuild_command_forces_index_rebuild`。修复前：`10 failed`，`calls["rebuild"]` 为 `False`（或未传）。修复后：`1 passed`。 |

### 问题 8：health 的 `kb_docs` 数目录文件，不是索引文档数

| 项 | 内容 |
|---|---|
| 现象 | N01 失败；`/api/health` 返回 `kb_docs=36`，但实际进入索引的是 35 篇。 |
| 假设 | 健康检查统计了 `knowledge_base/` 下所有文件，把 `README.md` 也算成了知识库文档。 |
| 验证 | 读 `service.py:70`（修复前）：`sum(1 for path in self.settings.kb_dir.rglob("*") if path.is_file())`。目录共 36 个文件，`index.docs_meta` 只有 35 个。 |
| 根因 | `starter/kbqa/service.py:70`（修复前）：按磁盘文件数计数。 |
| 修复 | `acae743` fix(health): report indexed documents instead of files on disk。 |
| 回归测试 | `test_health_counts_indexed_documents_not_files`。修复前：`10 failed`，`health["kb_docs"]` 为 3（KB-001、KB-002、README.md）而不是 2。修复后：`1 passed`。 |

### 问题 9：retriever 补位让同一篇长文档占满 `top_k`

| 项 | 内容 |
|---|---|
| 现象 | 实际查询“发票怎么开”的 top 5 出现 `KB-061` 三次，可能挤掉其他相关文档；检索题在边缘题上不稳定。 |
| 假设 | 每篇文档只占一格只作用于“命中片段”，补位阶段仍按 chunk 轮转，长文档可以用剩余片段占满名额。 |
| 验证 | 构造 3 个 chunk 的 KB-001 + 各 1 个 chunk 的 KB-002/KB-003，查询只命中 KB-001。旧代码 `top_k=3` 返回多个 KB-001 片段，文档集合不足 3 篇；修复后三篇各一段。 |
| 根因 | `starter/kbqa/retriever.py:299-305`（修复前）：`unscored` 按文档轮转补位，未优先补齐“尚未出现的文档”。 |
| 修复 | `a46e4eb` fix(retriever): fill top_k with distinct documents first。 |
| 回归测试 | `test_retriever_fills_top_k_with_distinct_documents_first`。修复前：`10 failed`，`{hit.doc_id for hit in result.hits}` 只有 KB-001（或不足三篇）。修复后：`1 passed`。 |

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

## 10. AI 用法

**用了哪些工具。** 本次用 OpenCode（AI 编程代理）读代码、定位问题、写回归测试和整理本文；
用 `pytest` 验证红绿，用 Python 的 `sqlite3` 直接核对 `data/pos.db`，用 `uvicorn` 起服务，
用 `eval/run_eval.py` 跑公开题。AI 没有修改 `eval/`、`data/`、`knowledge_base/`，
也没有把答案、数字或文档内容写进代码。

**AI 给过的错误诊断 1：把 M06 归因于 daily SQL。** AI 一开始认为是
`/api/metrics/daily` 的聚合写错。我让它先读 `tools.py` 的 daily 查询，并对照失败明细：
2026-06-12 的 `orders` 是对的，只有 `net_revenue` 和 `aov` 少 22.00；再直查源库，
发现当天有一条退款被 cleaning 删掉。由此排除了 daily，避免把正确的 SQL 改坏。
这个错误假设保留在 3.4 节。

**AI 给过的错误修复 2：假检索 patch 泄漏。** AI 最初把 `Retriever.search` 整个替换成
固定返回 `KB-013`，而且 patch 在类方法上，session 级 fixture 让假结果泄漏到后面的
真实检索测试。发现方式：`test_real_retrieval_finds_chinese_policy_document` 单独跑能过、
全量跑却拿到 `KB-013`。改成只替换冒烟测试 Service 实例的 `service.retriever.search`
后恢复，类方法保持原样。

**AI 给过的错误判断 3：“清掉旧缓存就够了”。** 实际清掉缓存后直接 `build_index`
仍只有 32 篇/32 片段，说明 loader、chunk、tokenizer 还有独立问题。因此没有停在
“删缓存”，而是按根因拆成多个提交，每条都先有红测试。

**怎么防止被 AI 带偏。** 所有结论都用独立证据复核：直查源库、临时 KB、先复现红测试。
不把“原有测试全绿”当成正确性证明——旧测试绿恰恰是因为假检索掩盖了真实问题。
是否修改 daily、是否保留 retriever 改动、提交如何拆分，由我确认后再执行。
