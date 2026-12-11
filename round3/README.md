# 第三轮：自造第三份材料，复测进阶口径

第二轮反馈说进阶 8 道全没过，但只给了文字现象、没给材料。这个目录是我自己补的
“第三次换材料复测”：**材料、编号、数字、文档全都不是仓库里那一份**，
用未修改的 `eval/run_eval.py` 跑我自己出的题。

## 里面有什么

```
round3/
  build_round3.py          生成数据、知识库、题库（期望值由独立实现算出）
  material/data/pos.db     1045 行明细：零金额、重复行、脏外键、日在前日期、混合订单
  material/knowledge_base/ 12 份文档：三版退款政策、两版储值政策、编号写错的通知、
                           html FAQ、GB18030 的旧 OA 导出、周报、README（不算文档）
  questions/advanced.jsonl 8 道进阶题（对应反馈的三类现象）
  questions/base.jsonl     6 道基础题（第一轮修的东西换材料还成不成立）
  questions/extra.jsonl    5 道同类边界（混单里的零金额、跨月问“变过吗”、只写年份）
  reports/after/           本轮代码跑出来的报告
  reports/before/          第一轮最后那次提交（12ebf6b）跑出来的报告
```

**期望值不是服务算的。** `build_round3.py` 里另写了一份 KB-001 第 2—4 节的实现
（`clean_rows` / `summary` / `daily`，只依赖标准库），题库里的数字全部来自这份实现。
服务算得对不对，由第二份实现对答案；两边不一致时，先查是谁错。

## 怎么跑

```bash
# 1) 生成（可重复：随机数固定种子 20261211）
python round3/build_round3.py

# 2) 用这份材料重建并起服务
cd starter
DATA_DIR=../round3/material/data \
KB_DIR=../round3/material/knowledge_base \
VAR_DIR=/tmp/r3-var \
python -m uvicorn kbqa.server:app --host 127.0.0.1 --port 8031

# 3) 跑题库（回到仓库根目录执行；eval/ 一行没改）
python eval/run_eval.py --base-url http://127.0.0.1:8031 \
  --questions round3/questions/advanced.jsonl \
  --kb round3/material/knowledge_base --out /tmp/r3-adv
```

## 结果

| 题库 | 第一轮最后提交 `12ebf6b` | 本次 `HEAD` |
|---|---|---|
| `advanced.jsonl`（8 道进阶） | **0.00 / 8.00** | **8.00 / 8.00** |
| `base.jsonl`（6 道基础） | 3.00 / 6.00 | **6.00 / 6.00** |
| `extra.jsonl`（5 道边界） | 2.00 / 5.00 | **5.00 / 5.00** |

第一轮那份代码在进阶题上是 0/8，和反馈对得上；基础题掉分的是三道含零金额明细的指标题
（其余三道检索题仍过，说明第一轮的检索修复在这份材料上也成立）。

## 8 道进阶题对应什么

| 题 | 考什么 | 判据 |
|---|---|---|
| X01 | 区间汇总里含零金额明细：订单数、销量、客单价不能被它们抬高 | KB-001 §4 + 契约 §1 |
| X02 | 只有零金额明细的一天：全 0，客单价 `null` | 同上 |
| X03 | 按天指标逐日核对（零金额日 / 混合日 / 只有退款的日子） | 同上 |
| X04 | 健康检查的 `valid_sales_rows` 与 `kb_docs`（编号冲突的文件不能顶替别人的编号） | 契约 §1 / §0 |
| X05 | 文件名 `KB-174`、文件头写 `KB-147`：`doc_id` 必须是 `KB-174` | 契约 §0 |
| X06 | 问 2026 年 5 月，要当时有效的 `KB-141`（48 小时那版） | 知识库 README §二.4 |
| X07 | 问 2026 年 6 月，要当时有效的 `KB-151`（送 50 那版） | 同上 |
| X08 | 问“今年 7 月”，要 `KB-142`——它现在已废止，但 7 月时还有效 | 同上 |

判定规则本身（端点相等怎么算、跨月为什么两版都留、什么情况下会失效、怎么加一道新题）
写在 [`../docs/VERSION_RULES.md`](../docs/VERSION_RULES.md)，要改这套规则的人看那一份。

## 这套题不覆盖什么

- 不是官方题库：42 道真实题目拿不到，这 19 道是按反馈的三类现象自己出的。
- 只覆盖四个契约接口，`/api/chat`、LLM 链路不在其中。
- 检索题只要求“前 5 条里有这份文档”，不判排名先后；排序质量不在这套题里衡量。
