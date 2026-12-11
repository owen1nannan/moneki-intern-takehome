# DEBUG_LOG

本文记录这次排查的完整过程：基线、证据、错误假设、修复顺序和最终验证。
第一轮结论先行：基线 **7.00 / 22.00**，修复后 **22.00 / 22.00**；没有修改
`eval/`、`data/`、`knowledge_base/`，也没有把任何答案、数字或文档内容写进代码。

第二轮收到反馈：换的第三份数据与知识库里，基础 34 道全过，进阶 8 道全没过。
本轮不提供数据包，所以下面第 10 节的三条记录都先用**自己造的数据和知识库**复现，
再改代码；公开题仍然 22/22。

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

## 8. 变更文件（第一轮）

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

## 10. 第二轮反馈：三类问题

这轮反馈只给了文字，没有数据和知识库，所以每条都先自己造一份：

- **数据**：`data/pos.db` 同结构（`stores` / `products` / `sales`），15 行明细，
  含三笔零金额（`0.00`、`¥0.00`、`0`）、一笔带空格的 `¥0.00`、重复行、脏外键、
  `DD-MM-YYYY` 日期、一条退款。
- **知识库**：两版退款政策（`KB-012` 2025-10-01 起、`KB-013` 2026-06-15 起）、
  两版储值政策（`KB-010` 2026-01-01 起、`KB-011` 2026-07-01 起）、
  一份文件名 `KB-074` 但文件头写 `doc_id: KB-047` 的通知，外加不算文档的 `README.md`。
- **跑法**：`python scripts/repro_round2.py`。脚本自己建临时目录，通过 `Settings`
  把服务指过去，走的是和 HTTP 同一套 `health / metrics_summary / metrics_daily / retrieve`。
  同一个脚本在修复前的提交 `cad72b5` 上跑，就是“红”的那一侧。

修复前后（同一个脚本、同一份材料）：

```text
修复前  valid_sales_rows=9   kept_rows=9(8 销售+1 退款)  summary: orders=7 qty=11 aov=11.43
        2026-07-02（只有零金额明细）: orders=4, aov=0.0
        2026年5月退款期限 → KB-047, KB-013, …       2026年6月充500 → KB-011, …
        外卖订单退款申请补充说明 → KB-047, …
修复后  valid_sales_rows=5   kept_rows=5(4 销售+1 退款)  summary: orders=3 qty=4  aov=26.67
        2026-07-02（只有零金额明细）: orders=0, aov=None
        2026年5月退款期限 → KB-012, …               2026年6月充500 → KB-010, …
        外卖订单退款申请补充说明 → KB-074, …
```

回归测试在 `starter/tests/test_round2_regressions.py`，同样只用临时源库和临时知识库。

### 问题 10：金额为 0 的明细被当成销售行

| 项 | 内容 |
|---|---|
| 现象 | 反馈第一条：`amount` 写成 `0.00`、`¥0.00`、`0` 的明细进了 `valid_sales_rows`、订单数和销量；只有这类明细的日期在按天指标里被算成“有订单”，客单价返回 `0.0` 而不是 `null`。 |
| 假设 | 先怀疑按天 SQL 把空值折算成 0（`aov` 用 `orders` 做分母，分母为 0 时才给 `None`），后来排除：只有当零金额行的 `order_id` 被算成订单时，分母才不为 0。真正的入口在清洗阶段。 |
| 验证 | 造 6 行数据：3 条零金额（`0.00`/`¥0.00`/`0` 各一条）、2 条正常销售（100.00、30.00）、1 条 -30.00 退款。修复前 `kept_rows=6`、`kept_sales_rows=5`（3 条零金额全落在销售侧）、`valid_sales_rows=6`、`orders=5`；正确值是 `3 / 2 / 3 / 2`。再读 `cleaning.py`：`parse_amount` 对 `0.00` 返回 `(0, "ok")`，`0` 既不是空也不是 `bad`，于是直接落到 `kept.append(... 1 if cents < 0 else 0)`，`is_refund=0`，被当成销售行。 |
| 根因 | `starter/kbqa/cleaning.py:122-147`（修复前）：金额只分“空/解析失败”和“解析成功”两种，解析成功后只按 `cents < 0` 区分退款与销售，`cents == 0` 落进销售侧；`tools.valid_sales_rows` 用 `COUNT(*)` 数全表，于是零金额行也算“有效行”。 |
| 修复 | `7351e65` fix(cleaning): 金额为 0 的明细既不是销售行也不是退款行。判断依据：KB-001 §3 的剔除清单确实没列 0 金额，但 §4 把销售行定义成 `amount > 0`、退款行定义成 `amount < 0`，契约 §1 的 `valid_sales_rows` 又只统计这两类——三类依据合起来，0 金额行两类都不是，不能进清洗表。这里选择在清洗阶段剔除（而不是在每条指标 SQL 里加 `amount_cents <> 0`）：一处口径、所有下游自动一致，也不会出现“健康检查说保留 5 行、汇总只认 4 行”的自相矛盾。台账里单列 `2b_zero_amount`，方便运营看到有多少行是这种。 |
| 回归测试 | `test_zero_amount_rows_are_neither_sales_nor_refund_rows`。修复前：`kept_rows 6 != 3`；修复后 `1 passed`。同一份材料在复现脚本里从 `valid_sales_rows=9/orders=7/aov=11.43` 变成 `5/3/26.67`，`2026-07-02` 从 `orders=4, aov=0.0` 变成 `orders=0, aov=None`。 |

### 问题 11：`doc_id` 取了文件头里写错的编号

| 项 | 内容 |
|---|---|
| 现象 | 反馈第二条：`KB-074` 开头的通知文件里写着 `doc_id: KB-047`，检索命中它时返回的 `doc_id` 是 `KB-047`。 |
| 假设 | 读 `loader.py` 就能看到 `meta.get("doc_id")` 优先于文件名，所以问题一定在这一行；但还得确认它不是“知识库真的有两份 KB-047”，否则改优先级会把另一份文档也改掉。 |
| 验证 | 造两份文件：`notices/KB-074_退款政策补充说明.md`（头里写 `doc_id: KB-047`）和 `reference/KB-047_供应商名录.md`（头里写 `KB-047`）。修复前 `{document.doc_id for document in documents} == {"KB-047"}`——`KB-074` 连“被跳过”都是静默的（只在 `kb_warnings` 里留一句“doc_id 重复”），检索只能返回 `KB-047`；`chunk_id` 也跟着变成 `KB-047#n`。 |
| 根因 | `starter/kbqa/loader.py:239-242`（修复前）：`doc_id = str(meta.get("doc_id") or (match.group(1) if match else ""))`，文件头优先。契约 §0 写的是“`doc_id` 指知识库文件名开头的编号”，文件头只是文档自己的一面之词。 |
| 修复 | `dead9db` fix(loader): doc_id 以文件名编号为准，文件头写错编号只告警。文件名没有 `KB-xxx` 的不再算文档（README 这类说明文件本来就不是资料）；文件头与文件名不一致时进 `kb_warnings`，方便运营回头改文件，而不是悄悄改编号。索引缓存版本同时加一到 `bm25-5`（`fadd149`），避免旧缓存里还留着错的 `doc_id`。 |
| 回归测试 | `test_doc_id_comes_from_filename_not_from_front_matter`。修复前：`{'KB-047'} != {'KB-047', 'KB-074'}`，检索首条 `doc_id` 是 `KB-047`；修复后 `1 passed`，首条是 `KB-074`，`chunk_id` 以 `KB-074#` 开头。 |

### 问题 12：问“过去某个时间”，拿回来的却是现在的版本

| 项 | 内容 |
|---|---|
| 现象 | 反馈第三条：问“2026年5月的时候外卖订单的退款期限”，前 5 条里没有当时有效的 `KB-012`；问“2026年6月的时候充500送多少”，没有当时有效的 `KB-010`。 |
| 假设 | 一开始以为是“已废止的文档被过滤掉、检索阶段取不回来”，想直接放宽过滤；但这样一来“现在的规定”又会和旧版混在一起。真正的错在判定时点：`/api/retrieve` 从来没看问句里的时间。 |
| 验证 | 先在本仓库现有知识库上复现（不用造数据）：`2026年5月的时候外卖订单的退款期限是多久` → `['KB-013','KB-001','KB-050','KB-029','KB-052']`，`2026年6月的时候充500送多少` → `['KB-050','KB-052','KB-011','KB-029','KB-027']`。两条都拿到了“今天（2026-09-01）有效”的版本。再看代码：`search()` 里 `as_of = as_of or self.today`，`/api/retrieve` 不传 `as_of`；而 `historical` 只看措辞（“以前/旧版/废止”），问句里写的是“2026年5月的时候”，一个词都不中。随后用自造的四份政策文档把三种情形都跑了一遍：两版并存（5 月→`KB-012`、6 月→`KB-013`）、`KB-013` 被 v3 取代（7 月→仍要 `KB-013`）、没有时间点（问“现在”→v3）。 |
| 根因 | `starter/kbqa/retriever.py:241-244`（修复前）：判定时点恒等于“今天”，生效日期只在“今天”这一个点上比大小；`historical` 只认措辞，不认问句里的日期。 |
| 修复 | `00372ea` fix(retriever): 按问句里的时间点判断当时有效的版本。`search()` 在调用方没给 `as_of` 时用 `parse_time(query)` 取问句里的时间点（`2026年5月` → 2026-05-31、`今年7月` → 2026-07-31），再用它做生效日期过滤：比这个时点晚生效的版本排除，被它之后的版本取代的旧版本保留；问句自带时间点时不再走“问旧版就关掉过滤”的兜底。同时补了 `timeparse._year_windows`：只写“2025 年”（没写月份）时按整年算，否则会被当成“今天”。 |
| 回归测试 | `test_past_date_query_returns_the_version_effective_then`、`test_past_date_query_keeps_a_version_that_was_superseded_later`。修复前：`'KB-012' not in ['KB-013','KB-013','KB-011','KB-011']`、`'KB-013' not in ['KB-017',…]`；修复后 `2 passed`。公开题 15 道检索题仍全过（问“现在”的 R08 拿 `KB-011`，问“今年 618”的 R07 拿 `KB-023`，都不受影响）。 |

### 本轮的变更文件

```text
starter/kbqa/cleaning.py            零金额行剔除（2b_zero_amount）
starter/kbqa/loader.py              doc_id 以文件名为准
starter/kbqa/retriever.py           按时点判定版本
starter/kbqa/timeparse.py          只写年份/半年时的时间窗
starter/kbqa/index.py              索引缓存版本 bm25-5
starter/tests/test_round2_regressions.py
starter/scripts/repro_round2.py     自造材料复现脚本
README.md / DEBUG_LOG.md / LEARNING.md
```

### 本轮没做 / 仍然存在的风险

1. **版本链靠 `superseded_by` 推**。旧版没写“被谁取代”、或新版没写 `effective_from` 时，
   `_effective_to` 拿不到区间，只能退化成“按生效日期降权”，不保证一定取到当时那一版。
   真正的做法是把同一份制度的各版本当成一个版本族做区间索引，见 `LEARNING.md` 第三条。
2. **时间说法只覆盖年份 / 半年 / 月 / 日 / 区间**。“2026 年第二季度”“近三个月”这类
   仍按“今天”算。要覆盖得引入更完整的时间表达式解析，而不是继续往正则里堆。
3. **零金额行的结论是从 §4 定义推出来的**。如果以后手册明确写“0 金额行保留为有效行、
   但不算订单”，`2b_zero_amount` 这条要改成“保留 + 下游过滤”，否则会矫枉过正。
4. 本轮没有真实题库可对分，验证方式是自造材料 + 公开题回归（仍 22/22）；
   评测用的第三份材料到手后，第一步仍是 `make rebuild` 后重跑这套回归。

## 11. 第三轮：自造第三份材料，复测进阶 8 道

第二轮我的验证只到“最小用例 + 公开题 22/22”，这不够：反馈里的 8 道进阶题我一道都没见过，
到底修没修好、换一份材料还成不成立，得另找办法证明。做法是**自造第三次换材料复测**：
新的数据、新的知识库、新的题，用**未修改的** `eval/run_eval.py` 打分。

关键在于期望值从哪来：题库里的每个数字都由 `round3/build_round3.py` 里
**另一份 KB-001 实现**（`clean_rows` / `summary` / `daily`，只依赖标准库）算出，
不调用服务代码。两边不一致时，先查是谁错。

### 11.1 材料

- `round3/material/data/pos.db`：1,045 行明细，门店 S01—S03、商品 P01—P05，
  6 月 1 日到 8 月 31 日；含零金额（`0.00`/`¥0.00`/`0`/带空格的 `¥0.00`）、
  完全重复行、脏门店脏商品、空金额、`qty=0`、`YYYY/M/D` 与 `DD-MM-YYYY` 两种旧格式、
  多商品订单、同一订单里“一行正常一行零金额”。
  另外特意留出两天空档：`2026-07-06` 只有零金额明细，`2026-07-08` 只有一条退款。
- `round3/material/knowledge_base/`：12 份文档，编号和仓库里那一份完全不重叠——
  退款政策三版（`KB-141` 2025-10-01 / `KB-142` 2026-06-15 / `KB-143` 2026-08-01）、
  储值政策两版（`KB-151` 2026-01-01 / `KB-152` 2026-07-01）、口径手册两版、
  文件名 `KB-174` 而文件头写 `KB-147` 的通知（且真的另有一份 `KB-147` 供应商名录）、
  html 的 FAQ、**GB18030 编码**的旧 OA 导出 txt、周报，以及不算文档的 `README.md`。
- `round3/questions/`：`advanced.jsonl`（8 道，对应反馈三类现象）、
  `base.jsonl`（6 道，第一轮修的东西换材料还成不成立）、
  `extra.jsonl`（5 道同类边界）。

### 11.2 结果（`python eval/run_eval.py`，未改一行）

| 题库 | 第一轮最后提交 `12ebf6b` | 本次 `HEAD` |
|---|---|---|
| 8 道进阶 | **0.00 / 8.00** | **8.00 / 8.00** |
| 6 道基础 | 3.00 / 6.00 | **6.00 / 6.00** |
| 5 道边界 | 2.00 / 5.00 | **5.00 / 5.00** |

原始报告在 `round3/reports/before/` 与 `round3/reports/after/`。
`12ebf6b` 就是反馈评测时的那份代码，它在进阶题上 0/8，与反馈“进阶 0/8”一致；
健康检查在那份代码上是 `kb_docs=11, valid_sales_rows=1028`，本次是 `12 / 1023`。

**这一步是这套题唯一的意义所在。** 第一次跑 HEAD 就是 8/8，我并没有就此收工——
把同一套题拿去跑 `12ebf6b`，得到 0/8，才说明题目真的卡住了三类现象；
如果那边也是 8/8，只能说明我出的题没卡到点子上。

### 11.3 8 道进阶题卡的是什么

| 题 | 考什么 | 判据 | 修复前的表现 |
|---|---|---|---|
| X01 | 区间汇总含零金额明细：订单数、销量、客单价不能被它们抬高 | KB-001 §4 + 契约 §1 | `orders=60 qty=112 aov=24.11`（应为 `56 / 106 / 25.84`） |
| X02 | 只有零金额明细的一天：全 0、客单价 `null` | 同上 | `aov=0.0` |
| X03 | 按天逐日核对（零金额日 / 混合日 / 只有退款日） | 同上 | 零金额日 `orders=3, aov=0.0` |
| X04 | `valid_sales_rows` 与 `kb_docs` | 契约 §1 / §0 | `1028 / 11`（应为 `1023 / 12`） |
| X05 | 文件名 `KB-174`、文件头写 `KB-147`：`doc_id` 必须是 `KB-174` | 契约 §0 | 返回 `KB-147`，且真 `KB-147` 被当成重复文档跳过 |
| X06 | 问 2026 年 5 月，要当时有效的 `KB-141` | 知识库 README §二.4 | 返回 `KB-142`（6 月 15 日才生效） |
| X07 | 问 2026 年 6 月，要当时有效的 `KB-151` | 同上 | 返回 `KB-152`（7 月 1 日才生效） |
| X08 | 问“今年 7 月”，要 `KB-142`——现在已废止，7 月时仍有效 | 同上 | 返回 `KB-143`（8 月 1 日才生效） |

### 11.4 这一轮又发现一处：问“一段时间”会把区间里的旧版挤掉

`extra.jsonl` 的 5 道边界里，`2026年5月到6月，外卖订单的退款期限变过吗` 一开始是红的。
原因是第二轮只做了“时点”语义：取整段的最后一天（6 月 30 日）判版本，于是 5 月还在生效的
`KB-141` 被当成“已被取代”排除，只剩 `KB-142`——问“变过吗”却看不到变之前那一版。

改成“**版本有效期与问句区间是否相交**”：区间是 `[5-01, 6-30]` 时，`KB-141`（至 6-15）与
`KB-142`（6-15 起）都算当时有效；问的是一天或一个月时，这个区间退化成原来的时点判断。
`956b5af` 修，回归测试 `test_queried_period_keeps_every_version_in_force`。
这条测试在 `00372ea`（第二轮的修复）上是红的，在 `956b5af` 上转绿——说明它是第二轮没覆盖到的，
不是事后凑出来的：

```text
# /tmp/r3-mid 是 00372ea 的 worktree，把 HEAD 的测试文件放进去跑
FAILED tests/test_round2_regressions.py::test_queried_period_keeps_every_version_in_force
E  assert 'KB-012' in ['KB-013', 'KB-013', 'KB-010', 'KB-010']
```

修完重跑：进阶 8/8、基础 6/6、边界 5/5，公开题仍 22/22；
再从 HEAD 的干净 checkout 跑一遍（新克隆只有 committed 的材料），仍是 `8/6/5` 全绿，
健康检查 `kb_docs=12 kb_chunks=19 valid_sales_rows=1023`。

规则本身给后来改的人单独写了一份说明：`docs/VERSION_RULES.md`
（时间表达支持到哪、端点相等的四种情形、什么情况下会失效、怎么加一道新题）。

### 11.5 交付前自查：又发现两处

做完第三轮后按契约逐条过了一遍边界（无数据区间、`start>end`、非法日期、小写门店编号、
`top_k=0/50`、空 query），再回头把时间说法挨个试，发现两处是自己修出来的新规则没盖到的：

**一、`X 之前` 被当成了 `X` 那天。** `2026年6月15日之前外卖订单多久内可以退款`
返回的是 `KB-013`（6 月 15 日当天起生效的那版），而问的是“之前”。
顺着查还发现 `X 之后` 更糟：`之后/以后` 在 `RELATIVE_FUTURE` 里被当成“从今天起往后”，
`2026年6月15日之后…` 的 `windows` 变成了 `[(6-15,6-15), (9-02,9-08)]`、`future=True`，
多出一个跟问题无关的未来窗口。也就是说这两个词当时只能“碰巧对”。

修法：给 `TimeSpec` 加 `bound`（`before` / `after`），判定时点各挪一天——
“之前”取这段时间**起点前一天**（`2026年6月15日之前` → 6-14，`2025年10月之前` → 2025-09-30），
“之后”取**终点后一天**；“没有日期的以后”（`以后怎么办`）仍然按未来窗口。
`Retriever.search` 遇到 `bound` 时把区间收成边界那一个点，不再拿整段去求交集。

**二、文件名编号大小写。** `kb-074_退款政策补充说明.md` 这种写法会被整份跳过
（`_DOC_ID` 只认大写），结果是 `kb_docs` 少一、那份文档永远检索不到。
契约只要求“文件名开头的编号”，没说必须大写，所以放宽成大小写不敏感，统一归一成大写。

两条都有回归测试，且在上一版提交 `1a2e890` 上是红的：

```text
test_bound_words_move_the_judgement_day        AttributeError: 'TimeSpec' object has no attribute 'bound'
test_before_after_pick_the_right_side…         assert 'KB-012' in ['KB-013', 'KB-013', 'KB-010', 'KB-010']
test_doc_id_accepts_lowercase_filename_prefix   assert [] == ['KB-074']
```

修完复查：`pytest` 39 passed、公开题 22/22、`round3` 8/6/5（`reports/after/` 已刷新）。

### 11.6 自查时看到、但没有改的三处

1. **`/api/metrics/daily` 的区间没有上限**：`2000-01-01..2100-01-01` 会返回 36,526 天、
   2.2 MB、耗时 0.34 秒。契约要求“区间内每一天都要有一条记录”，所以没截断；
   但超过评测脚本 2 MB 响应上限会被判失败。真实题目的区间都在数据周期内，不会触发。
2. **`store_id` / `product_id` 原样回显**：传 `s02` 就回 `s02`，过滤是按 `S02` 执行的。
   契约只规定字段存在与含义，没规定回显要不要归一，选择保留调用方原样。
3. **`top_k=0` 返回 422**：契约说 `top_k` 是“恰好返回几条”，没给下限；
   目前按 `ge=1` 校验，非法值用 422 拒绝，而不是悄悄改成 1。

### 11.7 这套题不覆盖什么

- 不是官方 42 道题：拿不到，只能按反馈的三类现象自己出。
- 只覆盖四个契约接口，`/api/chat` 与 LLM 链路不在其中。
- 检索题只判“前 5 条里有没有这份文档”，不判排名先后；排序质量没有仪器化。
- 自造材料再像，也不等于真实材料：真材料到手后第一步仍是 `rebuild` + 重跑这三套题。

## 12. AI 用法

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

### 第二轮（本轮）

**用了哪些工具。** 本轮用 WorkBuddy（AI 编程助手）读代码、写用例、整理文档；`pytest` 判红绿；
`scripts/repro_round2.py` 在临时目录里自造数据与知识库跑四个接口；`git worktree`
把修复前那次提交拉出来跑同一个脚本，用同一份材料对比前后；`uvicorn` +
`eval/run_eval.py` 复核公开题仍是 22/22。

**AI 给过的错误诊断（本轮 1）：以为零金额要改按天 SQL。** 反馈里“客单价返回 0 而不是空”
很像 `aov` 的分母写错。让它先读 `tools.daily_metrics`：`aov` 已经在 `orders` 为 0 时返回
`None`，说明分母之所以不为 0，是因为零金额行被算成了订单。于是改到清洗阶段，没有动 SQL。

**AI 给过的错误修复（本轮 2）：一次手滑把两行接在一起。** 改 `retriever.search` 时，
编辑工具把 `allowed: set[int] = set()` 和下一行 `filtered: list[dict] = []` 连成了同一行。
发现方式不是靠 AI 自查，而是跑测试前用 `Read` 回读了改动附近的行——第 245 行明显不对。
教训：AI 改完代码要回读那一段，不要只看它说“已修改”。

**AI 漏掉的边界（本轮 3）：只写年份的时间说法。** AI 第一版只处理“2026年5月”“今年7月”，
我拿 `2025年的时候退款期限是多久` 去试 `parse_time`，返回 `windows=[]`、`as_of=2026-09-01`
——问 2025 年却被当成今天。于是补了 `_year_windows`（整年 / 上半年 / 下半年）并加断言。

**本轮的判断由我拍板的地方。** 零金额行是“清洗阶段剔除”还是“保留但每条 SQL 过滤”，
以及“问句自带时间点时是否关掉 historical 兜底”，AI 给的是两个都能过的方案；
我选了前者（一处口径、下游一致）和“时间点优先”（避免放宽过滤后新旧版本混排），
理由写在第 10 节的两条“修复”里。

### 第三轮

**AI 主动提的改法，我先要了对照证据才接受。** 自造题里“5 月到 6 月变过吗”那一题红之后，
AI 提出把“取区间最后一天”改成“版本有效期与区间相交”。这个改法会放宽过滤，
放宽过滤最容易把检索搞乱，所以我先让它在 `00372ea` 上单独跑出一条红测试
（`assert 'KB-012' in ['KB-013', ...]`），确认这是第二轮没覆盖的语义，再接受改动，
并在同一轮里跑完公开题 22/22、进阶 8/8、基础 6/6、边界 5/5。

**AI 容易自证的地方，我反过来查。** 自造题库最大的风险是“自己出题自己过”：
AI 第一次跑就是 8/8，看着很像成功。我做的第一件事是拿同一套题去跑 `12ebf6b`
（反馈评测时的那份代码），得到 0/8——题目确实卡住了三类现象，才算这套题有用。
如果那边也 8/8，我会直接判定这套题作废重出。

**这一轮 AI 没有参与的判断。** “8 道进阶题该按什么切”“哪些边界值得额外出题”
（混单里的零金额、跨月问“变过吗”、只写年份）是我根据反馈原文和契约逐条定的；
AI 负责把材料造出来、把期望值用第二份实现算出来。
