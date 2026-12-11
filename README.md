# Moneki.ai 全栈开发实习生（AI 产品）：实操小任务

## 快速运行（本次实现）

服务代码在 `starter/`，本次只覆盖契约里的四个接口：
`GET /api/health`、`GET /api/metrics/summary`、`GET /api/metrics/daily`、
`POST /api/retrieve`。完整排查过程见 [DEBUG_LOG.md](DEBUG_LOG.md)。

### 安装依赖

需要 Python 3.12+；本次在 Python 3.13.9 上验证。

```bash
cd starter
python -m pip install -r requirements.txt
```

Linux/macOS 也可以用 `make setup`（需要 `uv`）。

### 重建清洗表与检索索引

```bash
cd starter
python -m kbqa.rebuild
```

等价于 `make rebuild`。换一套数据或知识库时，通过环境变量指定目录：

```bash
DATA_DIR=/path/to/data \
KB_DIR=/path/to/knowledge_base \
python -m kbqa.rebuild
```

PowerShell：

```powershell
$env:DATA_DIR = 'D:\path\to\data'
$env:KB_DIR = 'D:\path\to\knowledge_base'
python -m kbqa.rebuild
```

`VAR_DIR` 可选，默认是 `starter/var/`，清洗后的 `clean.db` 会写在那里。
`starter/.cache/index.json` 是生成物，已加入 `.gitignore`；首次启动或 rebuild
会自动生成，缓存键包含知识库文件内容，换 KB 后会自动失效。

### 启动服务

```bash
cd starter
python -m uvicorn kbqa.server:app --host 127.0.0.1 --port 8000
```

等价于 `make run`。契约默认按 `http://localhost:8000` 评测。

### 跑评测

从仓库根目录执行：

```bash
python eval/run_eval.py \
  --base-url http://localhost:8000 \
  --questions eval/public_questions.jsonl
```

### 跑测试

```bash
cd starter
python -m pytest tests -q
```

### 复现第二轮的三类问题

不看仓库里的 `data/` 和 `knowledge_base/`，脚本自己造一份（含零金额明细、
文件头编号写错的通知、两版制度）再跑四个接口：

```bash
cd starter
python scripts/repro_round2.py          # 打印 health / summary / daily / 检索结果
python scripts/repro_round2.py --keep   # 保留临时目录，方便手查
```

## 第二轮改了什么

三条都先自造用例复现，再改代码；每条一个提交，根因与复现过程见 [DEBUG_LOG.md](DEBUG_LOG.md) 第 10 节。

1. **金额为 0 的明细不再算有效行。** KB-001 第 3 节的剔除清单没列它，但第 4 节把
   销售行定义为 `amount > 0`、退款行定义为 `amount < 0`，契约第 1 节的
   `valid_sales_rows` 只统计这两类。所以 `0.00`、`¥0.00`、`0` 在清洗阶段剔除，
   台账里记为 `2b_zero_amount`；订单数、销量、按天客单价随之回到“没有订单就没有客单价”。
2. **`doc_id` 以文件名编号为准。** 文件头写错编号时只进 `kb_warnings`，不再让它覆盖文件名；
   文件名没有 `KB-xxx` 的文件（如 `README.md`）不算文档。
3. **检索按问句里的时间点判断当时有效的版本。** `/api/retrieve` 会解析
   `2026年5月的时候`、`今年7月`、`2025年` 这类时间点，用那一天去比各版本的
   `effective_from` / 取代日期：问过去就取当时有效的版本，没写时间的问句仍按契约的今天。

换数据或知识库后仍只需 `python -m kbqa.rebuild`；索引缓存版本升到 `bm25-5`，
`doc_id` 来源变化会让旧缓存自动失效。

## 第三轮：自造第三份材料，复测进阶题

官方那 42 道题拿不到，所以自己造了第三套材料（编号、数字、文档全不同），
用**未修改的** `eval/run_eval.py` 打分。材料、题库、报告都在 `round3/`，
说明见 [round3/README.md](round3/README.md)。

| 题库 | 第一轮最后提交 `12ebf6b` | 现在 |
|---|---|---|
| 8 道进阶（零金额 / doc_id / 历史版本） | 0.00 / 8.00 | **8.00 / 8.00** |
| 6 道基础 | 3.00 / 6.00 | **6.00 / 6.00** |
| 5 道同类边界 | 2.00 / 5.00 | **5.00 / 5.00** |

```bash
python round3/build_round3.py            # 生成材料与题库（种子固定，可重复）
cd starter
DATA_DIR=../round3/material/data KB_DIR=../round3/material/knowledge_base \
VAR_DIR=/tmp/r3-var python -m uvicorn kbqa.server:app --port 8031
# 回到仓库根目录
python eval/run_eval.py --base-url http://127.0.0.1:8031 \
  --questions round3/questions/advanced.jsonl --kb round3/material/knowledge_base --out /tmp/r3
```

期望值由 `round3/build_round3.py` 里另一份 KB-001 实现算出，不调用服务代码；
“修复前 0/8”这一列是该套题是否有效的判据——如果旧代码也能 8/8，说明题没出到点子上。

检索怎么判定“哪一版有效”（时间表达、端点相等、跨月取两版、失效场景、加题步骤）
见 [docs/VERSION_RULES.md](docs/VERSION_RULES.md)。

## 交付前自查

按契约逐条过了一遍接口边界，另外补了两处先前没盖到的：

- **`X 之前 / X 之后` 按边界判版本**：此前 `2026年6月15日之前…` 会当成“就在 6 月 15 日”，
  拿到当天才生效的新版；`之后` 还会被当成“从今天起往后”多出一个未来窗口。
- **文件名编号大小写不敏感**：`kb-074_退款说明.md` 这种写法此前会被整份跳过。

两处都先在上一个提交上跑出红测试才改。自查时看到、但没改的三处（`daily` 区间无上限、
`store_id` 原样回显、`top_k=0` 返回 422）和理由写在 `DEBUG_LOG.md` 第 11.6 节。

## 时间

任务分两轮。

- 第一轮 **48 小时**，从收到本作业包起算。
- 第二轮 **24 小时**，从收到我们的反馈起算。

两轮的截止时间都以我们发给你的消息里写明的时间（北京时间）为准。
到点交，做到哪算哪；我们以截止前的最后一个提交为准。

## 背景

这份作业是一个模拟场景：一家有 5 家门店的连锁餐饮品牌，下文的“公司”都指它。
公司的运营每天要查两类东西：数字是多少（查数据库），以及按规定该怎么办（查公司文档）。

你接手的是前同事留下的一个 Python 服务。
它能启动，自带的测试也是绿的，但运营的反馈是“该搜到的文档搜不到，数字也对不上”。
你的任务是找出原因并修好它。

系统的“今天”固定为 2026-09-01，所有“现在”“最近”都以这一天为准。

## 范围

只看四个接口，定义见 `docs/API_CONTRACT.md`：

- `GET /api/health`
- `GET /api/metrics/summary`
- `GET /api/metrics/daily`
- `POST /api/retrieve`

这次不需要大模型，不需要任何 Key，也不需要做前端。
服务里还有别的接口，不在这次范围内，不用管。

## 你拿到了什么

| 目录 | 内容 |
|---|---|
| `data/` | POS 导出的数据库 `pos.db`（SQLite），以及同内容的 `sales.csv`、`stores.csv`、`products.csv` |
| `knowledge_base/` | 公司内部文档：口径手册、制度、通知、门店档案、店长周报、参考表，格式有 `.md`、`.txt`、`.html` |
| `starter/` | 前同事留下的服务，附交接文档 |
| `eval/` | 公开题库 `public_questions.jsonl` 和评测脚本 `run_eval.py` |
| `docs/API_CONTRACT.md` | **必须遵守的 API 契约**，我们用同一个脚本评测所有人 |

`sales` 表：

| order_id | date | store_id | product_id | qty | amount | payment |
|---|---|---|---|---|---|---|
| 订单号 | 日期 | 门店外键 | 商品外键 | 数量 | 金额 | 支付方式 |

`stores`：store_id / store_name / category / district。
`products`：product_id / product_name / product_category / unit_price。

数据按真实 POS 导出的样子生成，有重复、缺失、格式不一和脏外键。
怎么清洗、营业额怎么算、退款算不算，公司有成文口径，就在知识库里。
知识库也和真实情况一样：有过期的旧版本，有互相矛盾的说法，有估算的数字，不是每份文档都可信。

## 开始之前：把服务和评测跑起来

需要 Python 3.12，开两个终端。

终端 A，从作业包根目录（也就是这份 README 所在的目录）开始：

```bash
cd starter
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt   # 装了 uv 的，也可以用 make setup 代替这两行
make rebuild                                  # 从 ../data 和 ../knowledge_base 生成清洗表和检索索引
make run                                      # 服务起在 http://localhost:8000
```

终端 B，在作业包根目录：

```bash
python3 eval/run_eval.py --base-url http://localhost:8000 --questions eval/public_questions.jsonl
```

第一次跑分很低是正常的。
评测脚本只依赖 Python 标准库，更多用法见 `eval/README.md`。

## 第一轮：找出原因并修好

1. 先跑一遍公开评测，记下初始得分。
2. 找出它答错的根因并修好。
   问题不止一处，而且会互相遮挡：修掉一处之后分数可能纹丝不动，因为下一处还坏着。
3. 写 `DEBUG_LOG.md`，每个问题一条，格式如下：

   | 项 | 写什么 |
   |---|---|
   | 现象 | 你是怎么注意到的（哪道题、哪个输出、哪条日志） |
   | 假设 | 你当时的猜测，包括猜错后排除掉的 |
   | 验证 | 你做了什么实验来证实或排除，贴关键输出 |
   | 根因 | 具体到文件和行 |
   | 修复 | 对应的 commit |
   | 回归测试 | 测试名，以及它在修复前确实是红的证据 |

4. 在 `DEBUG_LOG.md` 末尾加一节“AI 用法”：用了哪些工具；AI 给过你哪些错误的诊断或错误的修复，你是怎么发现的。
   没用 AI 的，写明没用即可。

你可以在 starter 上直接改，也可以用别的技术栈重写。
即使重写，对 starter 里这些问题的根因分析仍然要交。

## 第二轮：根据反馈改进

第一轮截止后，我们会把你的服务接到另一份数据和知识库上（结构相同，数字不同，文档有增有改），用另一套题跑一遍。
然后把评测报告、那份数据、那份知识库和那套题一起发给你。

收到后你有 24 小时：

1. 根据报告继续改进。
2. 写 `LEARNING.md`，一页以内，回答三个问题：
   - 做这个任务之前你不会、现在会了的是什么，你是怎么学会的。
   - 第一轮里你哪个判断是错的，后来是怎么发现的。
   - 如果再给你一周，你会接着做什么，为什么。

这一页请用你自己的话写，写具体的事。

## 硬性要求

- **不要修改 `eval/`、`data/`、`knowledge_base/` 里的任何文件**。
  评测时我们会把这三个目录换成自己的版本。
- **不要把题目的答案、数字或文档内容写死在代码里**。
  换了数据和知识库之后，执行你的重建命令，服务应当照常工作。
- **按过程分次提交**。
  只有一个提交的仓库不看。
- 需求有模糊的地方，自己拍板，把假设和理由写进 `DEBUG_LOG.md` 或 README，然后继续往下做。

## 提交什么

1. 代码托管在 GitHub，完成后把仓库链接发给我们。
   默认 public；如果你希望 private，先告诉我们。
2. 仓库根目录的 `README.md`：跑起来的步骤，包含重建命令。
3. 仓库根目录的 `DEBUG_LOG.md`（第一轮）。
4. 仓库根目录的 `LEARNING.md`（第二轮）。

## 我们怎么看

- 我们按你的 README 在干净环境里把服务跑起来，用评测脚本打分。
  分数只是门槛，不是排名。
- 我们更看重三件事：你怎么定位问题，你怎么确认修好了，你从反馈里学到了什么。
- 题目之外你觉得该做的事，做了就写进 README，我们会看。
- 可以使用任何 AI 编程工具，这也是我们团队日常的开发方式。
  用 AI 不减分；说不清哪些是自己的判断才减分。

## 线上面试

两轮都完成后，我们会邀请一部分同学参加 30 分钟的线上面试，屏幕共享，用你自己的作品。
不考八股。
内容是讲你自己的调试过程、现场学一样新东西并用上、现场定位一个小问题。
现场同样可以用 AI 工具。

## 最后

不要默认任何人说的都是对的，包括前同事的交接文档。
