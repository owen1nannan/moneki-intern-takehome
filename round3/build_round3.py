"""第三轮：自己造第三份材料（数据 + 知识库）和 8 道进阶题，用来复测进阶口径。

为什么要有这一份：

- 第二轮反馈说进阶 8 道全没过，只给了三个自然段的现象，没有材料。第二轮我造的是
  “最小用例”（`starter/scripts/repro_round2.py`），只够证明单个根因。
- 这里造的是**另一整套材料**：结构同 `data/`、`knowledge_base/`，但门店、商品、
  日期、文档编号、数字全都不同，文档里也有版本链和编号写错的通知。
  用它跑 `eval/run_eval.py`（原样不改），就是“换材料复测”。
- 期望值**不来自服务代码**：下面 `clean_rows` / `summary` / `daily` 是照着
  `KB-001` 第 2—4 节另写的一份实现，只依赖标准库。服务算得对不对，由这第二份实现对答案。

用法：

    python round3/build_round3.py          # 重写 material/ 与 questions/
    python round3/build_round3.py --check  # 只打印期望值，不写文件
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sqlite3
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MATERIAL = ROOT / "material"
DATA_DIR = MATERIAL / "data"
KB_DIR = MATERIAL / "knowledge_base"
QUESTIONS_DIR = ROOT / "questions"

TODAY = date(2026, 9, 1)

# ---------------------------------------------------------------- 材料：维表

STORES = [
    ("S01", "Super Souper 一号店", "主食", "上海"),
    ("S02", "Makai Poke 二号店", "轻食", "上海"),
    ("S03", "Juicy Bao Bao 三号店", "面点", "杭州"),
]

PRICES = {
    "P01": Decimal("5.00"),
    "P02": Decimal("12.50"),
    "P03": Decimal("18.00"),
    "P04": Decimal("22.00"),
    "P05": Decimal("9.00"),
}
PRODUCTS = [
    ("P01", "味噌拉面", "主食", 5.0),
    ("P02", "三文鱼poke", "轻食", 12.5),
    ("P03", "冷萃乌龙茶", "饮品", 18.0),
    ("P04", "牛肉poke", "轻食", 22.0),
    ("P05", "小笼包", "面点", 9.0),
]
PAYMENTS = ["现金", "微信", "支付宝", "会员储值"]


# ---------------------------------------------------------------- 材料：明细

#: 手写的边界样本。日期挑 07-05 到 07-10，正好落在下面的进阶题区间里。
HANDCRAFTED = [
    # 一张多商品订单（同 order_id、不同商品），必须都保留、只算 1 单。
    ("R1001", "2026-07-05", "S01", "P01", "2", "40.00", "微信"),
    ("R1001", "2026-07-05", "S01", "P02", "1", "20.00", "微信"),
    ("R1002", "2026-07-05", "S02", "P03", "1", "¥25.00", "现金"),
    # 2026-07-06：只有零金额明细（三种写法），这一天不该有订单、不该有客单价。
    ("R1003", "2026-07-06", "S01", "P01", "1", "0.00", "现金"),
    ("R1004", "2026-07-06", "S02", "P02", "2", "¥0.00", "支付宝"),
    ("R1005", "2026-07-06", " s03 ", "p04 ", "1", "0", "现金"),
    # 同一订单里一行正常、一行零金额：订单只算 1 单，销量只算正常那一行。
    ("R1006", "2026-07-07", "S01", "P01", "1", "30.00", "微信"),
    ("R1006", "2026-07-07", "S01", "P02", "1", "0.00", "微信"),
    # 与上一行完全相同的重复行，要去掉。
    ("R1006", "2026-07-07", "S01", "P01", "1", "30.00", "微信"),
    # 旧 POS 的日在前格式：18-07-2026？不，这里是 07-07-2026 = 2026 年 7 月 7 日。
    ("R1009", "07-07-2026", "S01", "P01", "1", "18.00", "现金"),
    # 2026-07-08：只有一条退款，净营业额为负、订单数为 0、客单价为空。
    ("R1007", "2026-07-08", "S01", "P01", "1", "-30.00", "微信"),
    # 脏数据：脏门店、脏商品、空金额、qty=0、日期解析不了。
    ("R1010", "2026-07-09", "S99", "P01", "1", "10.00", "现金"),
    ("R1011", "2026-07-09", "S01", "P99", "1", "10.00", "现金"),
    ("R1012", "not-a-date", "S01", "P01", "1", "10.00", "现金"),
    ("R1013", "2026-07-09", "S01", "P01", "1", "   ", "现金"),
    ("R1014", "2026-07-09", "S01", "P01", "0", "10.00", "现金"),
    # 带空格的零金额，落在有正常流水的一天里。
    ("R1015", "2026-07-10", "S02", "P03", "1", " ¥0.00 ", "微信"),
]

#: 这些日期只放手写样本，不再补批量流水（否则“只有零金额明细的日期”就不成立了）。
QUIET_DAYS = {"2026-07-06", "2026-07-08"}


def bulk_rows() -> list[tuple]:
    """批量流水：确定性的伪随机，模拟真实导出的“有重复、格式不一”。

    期望值由下面那份独立实现算，所以这里只关心数据长得像不像真的。
    """
    rng = random.Random(20261211)
    rows: list[tuple] = []
    seq = 2000
    day = date(2026, 6, 1)
    last = date(2026, 8, 31)
    while day <= last:
        if day.isoformat() not in QUIET_DAYS:
            for _ in range(rng.randint(6, 16)):
                seq += 1
                product = rng.choice(sorted(PRICES))
                qty = rng.randint(1, 3)
                cents = int(PRICES[product] * 100) * qty
                if rng.random() < 0.10:            # 活动价：实收与建档价对不上
                    cents = cents * 9 // 10
                amount = "%.2f" % (Decimal(cents) / 100)
                if rng.random() < 0.04:            # 退款行
                    amount = "-" + amount
                if seq % 41 == 0:
                    amount = "¥" + amount
                store = rng.choice([s[0] for s in STORES])
                if seq % 89 == 0:
                    store = store.lower()
                date_text = day.isoformat()
                if seq % 67 == 0:
                    date_text = "%d/%d/%d" % (day.year, day.month, day.day)
                rows.append(
                    ("B%05d" % seq, date_text, store, product, str(qty), amount,
                     rng.choice(PAYMENTS))
                )
                if seq % 97 == 0:                  # 完全重复的行
                    rows.append(rows[-1])
        day += timedelta(days=1)
    return rows


# ---------------------------------------------------------------- 独立实现（KB-001）

_CURRENCY = {ord(char): None for char in "¥￥ \t\u3000"}
_ID_MAP = str.maketrans("", "", " \t\u3000")

_YMD_DASH = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_YMD_SLASH = re.compile(r"^(\d{4})/(\d{1,2})/(\d{1,2})$")
_DMY_DASH = re.compile(r"^(\d{1,2})-(\d{1,2})-(\d{4})$")


def _norm_id(value):
    return (value or "").translate(_ID_MAP).upper()


def _parse_day(value):
    """KB-001 §2.2：三种格式，`DD-MM-YYYY` 日在前。"""
    text = (value or "").strip()
    for pattern, order in ((_YMD_DASH, "ymd"), (_YMD_SLASH, "ymd"), (_DMY_DASH, "dmy")):
        match = pattern.match(text)
        if not match:
            continue
        a, b, c = (int(part) for part in match.groups())
        try:
            return date(a, b, c) if order == "ymd" else date(c, b, a)
        except ValueError:
            return None
    return None


def _parse_cents(value):
    """KB-001 §2.3：去掉 `¥` 与首尾空白后按数字解析；空金额返回 None。"""
    text = (value or "").translate(_CURRENCY)
    if not text:
        return None
    try:
        return int((Decimal(text) * 100).to_integral_value())
    except Exception:  # noqa: BLE001 - 这一段就是“解析不了就别当数”
        return None


def _parse_qty(value):
    try:
        return int(Decimal((value or "").strip()))
    except Exception:  # noqa: BLE001
        return None


def clean_rows(rows: list[tuple]) -> tuple[list[dict], Counter]:
    """KB-001 §2—§4：规范化、按顺序剔除、按七个字段去重。"""
    store_ids = {_norm_id(item[0]) for item in STORES}
    product_ids = {_norm_id(item[0]) for item in PRODUCTS}
    ledger: Counter = Counter()
    seen: set[tuple] = set()
    kept: list[dict] = []
    for order_id, raw_date, store_id, product_id, raw_qty, raw_amount, payment in rows:
        ledger["raw"] += 1
        day = _parse_day(raw_date)
        if day is None:
            ledger["bad_date"] += 1
            continue
        cents = _parse_cents(raw_amount)
        if cents is None:
            ledger["empty_amount"] += 1
            continue
        if cents == 0:
            # 销售行是 > 0、退款行是 < 0，0 分两类都不是（第二轮的结论）。
            ledger["zero_amount"] += 1
            continue
        qty = _parse_qty(raw_qty)
        if qty is None or qty <= 0:
            ledger["bad_qty"] += 1
            continue
        store = _norm_id(store_id)
        if store not in store_ids:
            ledger["bad_store"] += 1
            continue
        product = _norm_id(product_id)
        if product not in product_ids:
            ledger["bad_product"] += 1
            continue
        key = (order_id.strip(), day.isoformat(), store, product, qty, cents, payment.strip())
        if key in seen:
            ledger["duplicate"] += 1
            continue
        seen.add(key)
        kept.append(
            {
                "order_id": key[0],
                "date": key[1],
                "store_id": store,
                "product_id": product,
                "qty": qty,
                "cents": cents,
                "payment": key[6],
            }
        )
    ledger["kept"] = len(kept)
    ledger["sales"] = sum(1 for row in kept if row["cents"] > 0)
    ledger["refund"] = sum(1 for row in kept if row["cents"] < 0)
    return kept, ledger


def _within(row, start, end, store_id=None, product_id=None) -> bool:
    if not (start <= row["date"] <= end):
        return False
    if store_id and row["store_id"] != _norm_id(store_id):
        return False
    if product_id and row["product_id"] != _norm_id(product_id):
        return False
    return True


def _round2(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.01")))


def summary(kept, start, end, store_id=None, product_id=None) -> dict:
    rows = [row for row in kept if _within(row, start, end, store_id, product_id)]
    net_cents = sum(row["cents"] for row in rows)
    refund_cents = -sum(row["cents"] for row in rows if row["cents"] < 0)
    orders = len({row["order_id"] for row in rows if row["cents"] > 0})
    qty = sum(row["qty"] for row in rows if row["cents"] > 0) - sum(
        row["qty"] for row in rows if row["cents"] < 0
    )
    aov = _round2(Decimal(net_cents) / 100 / orders) if orders else None
    return {
        "net_revenue": float(Decimal(net_cents) / 100),
        "refund_amount": float(Decimal(refund_cents) / 100),
        "orders": orders,
        "qty": qty,
        "aov": aov,
    }


def daily(kept, start, end, store_id=None, product_id=None) -> list[dict]:
    rows = [row for row in kept if _within(row, start, end, store_id, product_id)]
    by_day: dict[str, list[dict]] = {}
    for row in rows:
        by_day.setdefault(row["date"], []).append(row)
    days = []
    cursor, last = date.fromisoformat(start), date.fromisoformat(end)
    while cursor <= last:
        items = by_day.get(cursor.isoformat(), [])
        net_cents = sum(item["cents"] for item in items)
        orders = len({item["order_id"] for item in items if item["cents"] > 0})
        days.append(
            {
                "date": cursor.isoformat(),
                "net_revenue": float(Decimal(net_cents) / 100),
                "orders": orders,
                "aov": _round2(Decimal(net_cents) / 100 / orders) if orders else None,
            }
        )
        cursor += timedelta(days=1)
    return days


# ---------------------------------------------------------------- 知识库

KB_DOCS: list[tuple[str, str, bytes | str]] = []


def _md(relative: str, front: str, body: str) -> tuple[str, str, str]:
    return relative, "md", "---\n%s\n---\n\n%s" % (front, body)


KB_DOCS = [
    _md(
        "handbook/KB-101_指标口径手册_v4.md",
        "doc_id: KB-101\ntitle: 指标口径手册 v4\ntype: 手册\nstatus: 现行\n"
        "effective_from: 2026-05-01\nupdated_at: 2026-05-01",
        "# 指标口径手册 v4\n\n"
        "## 4. 指标定义\n\n"
        "- 退款行：清洗后 amount < 0 的行。\n"
        "- 销售行：清洗后 amount > 0 的行。\n"
        "- 净营业额 = 销售行金额之和 + 退款行金额之和。\n"
        "- 有效订单数 = 销售行中不同 order_id 的个数。\n"
        "- 客单价 = 净营业额 ÷ 有效订单数。\n"
        "- 销量 = 销售行 qty 之和减去退款行 qty 之和。\n",
    ),
    _md(
        "handbook/KB-102_指标口径手册_v3.md",
        "doc_id: KB-102\ntitle: 指标口径手册 v3\ntype: 手册\nstatus: 已废止\n"
        "effective_from: 2025-09-01\nsuperseded_by: KB-101\nupdated_at: 2026-05-01",
        "# 指标口径手册 v3\n\n"
        "退款不计入营业额，客单价按明细行数计算。本版自 2026-05-01 起被 KB-101 取代。\n",
    ),
    _md(
        "policies/KB-141_退款政策_v1.md",
        "doc_id: KB-141\ntitle: 退款政策 v1\ntype: 政策\nstatus: 已废止\n"
        "effective_from: 2025-10-01\nsuperseded_by: KB-142\nupdated_at: 2026-06-15",
        "# 退款政策 v1\n\n"
        "## 三、时限\n\n"
        "外卖订单在订单送达后 48 小时内可以申请退款，逾期不再受理。\n",
    ),
    _md(
        "policies/KB-142_退款政策_v2.md",
        "doc_id: KB-142\ntitle: 退款政策 v2\ntype: 政策\nstatus: 已废止\n"
        "effective_from: 2026-06-15\nsuperseded_by: KB-143\nupdated_at: 2026-08-01",
        "# 退款政策 v2\n\n"
        "## 三、时限\n\n"
        "外卖订单在订单送达后 24 小时内可以申请退款，逾期不再受理。\n",
    ),
    _md(
        "policies/KB-143_退款政策_v3.md",
        "doc_id: KB-143\ntitle: 退款政策 v3\ntype: 政策\nstatus: 现行\n"
        "effective_from: 2026-08-01\nupdated_at: 2026-07-20",
        "# 退款政策 v3\n\n"
        "## 三、时限\n\n"
        "外卖订单在订单送达后 7 天内可以申请退款，逾期不再受理。\n",
    ),
    _md(
        "policies/KB-151_会员储值政策_v1.md",
        "doc_id: KB-151\ntitle: 会员储值政策 v1\ntype: 政策\nstatus: 已废止\n"
        "effective_from: 2026-01-01\nsuperseded_by: KB-152\nupdated_at: 2026-07-01",
        "# 会员储值政策 v1\n\n"
        "## 二、充值赠送\n\n"
        "单笔充值 500 元送 50 元，赠送金额当日到账。\n",
    ),
    _md(
        "policies/KB-152_会员储值政策_v2.md",
        "doc_id: KB-152\ntitle: 会员储值政策 v2\ntype: 政策\nstatus: 现行\n"
        "effective_from: 2026-07-01\nupdated_at: 2026-06-24",
        "# 会员储值政策 v2\n\n"
        "## 二、充值赠送\n\n"
        "单笔充值 500 元送 80 元，赠送金额当日到账。\n",
    ),
    # 文件名是 KB-174，文件头却写着 KB-047 那一族的编号：契约要求以文件名为准。
    _md(
        "notices/KB-174_退款政策补充说明.md",
        "doc_id: KB-147\ntitle: 退款政策补充说明\ntype: 通知\nstatus: 现行\n"
        "effective_from: 2026-08-20\nupdated_at: 2026-08-20",
        "# 退款政策补充说明\n\n"
        "门店受理外卖订单的退款申请时，先核对送达时间与订单号，再按现行退款政策处理；\n"
        "退款申请要先核对什么，以本说明与实际送达记录为准。\n",
    ),
    _md(
        "reference/KB-147_供应商名录.md",
        "doc_id: KB-147\ntitle: 供应商名录\ntype: 参考\nstatus: 现行\n"
        "effective_from: 2026-05-01\nupdated_at: 2026-05-01",
        "# 供应商名录\n\n"
        "| 品类 | 供应商 | 联系人 |\n|---|---|---|\n"
        "| 三文鱼 | 海联水产 | 王经理 |\n| 牛肉 | 草原牧业 | 李经理 |\n",
    ),
    (
        "reference/KB-161_常见问题FAQ.html",
        "html",
        "<!DOCTYPE html><html><head><title>常见问题 FAQ</title></head><body>"
        "<h1>常见问题</h1>"
        "<p>发票怎么开：结账时向收银员提供抬头与税号，电子发票在 24 小时内发到邮箱。</p>"
        "<p>会员余额可以在五家门店通用。</p>"
        "</body></html>",
    ),
    (
        "legacy/KB-162_旧OA导出_营业时间.txt",
        # 旧 OA 导出是 GB18030，按字节写进去，验证解码兜底。
        "gb18030",
        "标题：营业时间（旧 OA 导出）\n\n"
        "周一至周四 11:00-21:00。周五晚上营业到 22:30。\n"
        "周六周日 10:30-22:30。节假日以门店公告为准。\n",
    ),
    _md(
        "reports/KB-171_S01店长周报_0803-0809.md",
        "doc_id: KB-171\ntitle: S01 店长周报 0803-0809\ntype: 周报\nstatus: 现行\n"
        "effective_from: 2026-08-10\nstores: [S01]\nupdated_at: 2026-08-10",
        "# S01 店长周报 0803-0809\n\n"
        "本周营业额约 3.2 万（估算），客流比上周略降。\n",
    ),
]

README_TEXT = (
    "# 知识库目录说明（第三轮材料）\n\n"
    "本文件只是目录说明，不编号，不列入文档清单。\n\n"
    "制度换版不删旧版：旧版留在原位，状态改为“已废止”，"
    "要查“当时有效”的规定，看各版本的生效日期。\n"
)


def write_kb() -> None:
    for relative, kind, payload in KB_DOCS:
        path = KB_DIR / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(payload, bytes):
            path.write_bytes(payload)
        elif kind == "gb18030":
            path.write_bytes(payload.encode("gb18030"))
        else:
            path.write_text(payload, encoding="utf-8")
    (KB_DIR / "README.md").write_text(README_TEXT, encoding="utf-8")


def write_data(rows: list[tuple]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / "pos.db"
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(path)
    try:
        conn.executescript(
            """
            CREATE TABLE stores (store_id TEXT PRIMARY KEY, store_name TEXT,
                                 category TEXT, district TEXT);
            CREATE TABLE products (product_id TEXT PRIMARY KEY, product_name TEXT,
                                   product_category TEXT, unit_price REAL);
            CREATE TABLE sales (order_id TEXT, date TEXT, store_id TEXT, product_id TEXT,
                                qty TEXT, amount TEXT, payment TEXT);
            """
        )
        conn.executemany("INSERT INTO stores VALUES (?,?,?,?)", STORES)
        conn.executemany("INSERT INTO products VALUES (?,?,?,?)", PRODUCTS)
        conn.executemany("INSERT INTO sales VALUES (?,?,?,?,?,?,?)", rows)
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------- 题库

def _num(field: str, value, tol=0.0) -> dict:
    return {"value": value, "tol": tol}


def _metrics_expect(values: dict) -> dict:
    expect = {}
    for name in ("net_revenue", "refund_amount"):
        expect[name] = _num(name, values[name], 0.01)
    expect["orders"] = _num("orders", values["orders"], 0)
    expect["qty"] = _num("qty", values["qty"], 0)
    expect["aov"] = _num("aov", values["aov"], 0.01)
    return expect


def _daily_expect(days: list[dict]) -> list:
    items = []
    for day in days:
        items.append(
            {
                "date": day["date"],
                "net_revenue": _num("net_revenue", day["net_revenue"], 0.01),
                "orders": _num("orders", day["orders"], 0),
                "aov": _num("aov", day["aov"], 0.01),
            }
        )
    return items


def build_questions(kept, ledger: Counter) -> tuple[list[dict], list[dict], list[dict]]:
    advanced = [
        # --- 零金额明细：进汇总、进按天、进健康检查都不行 ---------------------
        {
            "id": "X01",
            "category": "metrics",
            "points": 1,
            "request": {
                "method": "GET",
                "path": "/api/metrics/summary",
                "params": {"start": "2026-07-05", "end": "2026-07-10"},
            },
            "expect": _metrics_expect(summary(kept, "2026-07-05", "2026-07-10")),
        },
        {
            "id": "X02",
            "category": "metrics",
            "points": 1,
            "request": {
                "method": "GET",
                "path": "/api/metrics/summary",
                "params": {"start": "2026-07-06", "end": "2026-07-06"},
            },
            "expect": _metrics_expect(summary(kept, "2026-07-06", "2026-07-06")),
        },
        {
            "id": "X03",
            "category": "metrics",
            "points": 1,
            "request": {
                "method": "GET",
                "path": "/api/metrics/daily",
                "params": {"start": "2026-07-06", "end": "2026-07-08"},
            },
            "expect": {},
            "expect_days": _daily_expect(daily(kept, "2026-07-06", "2026-07-08")),
        },
        {
            "id": "X04",
            "category": "health",
            "points": 1,
            "request": {"method": "GET", "path": "/api/health", "params": {}},
            "expect": {
                "kb_docs": _num("kb_docs", len(KB_DOCS), 0),
                "valid_sales_rows": _num("valid_sales_rows", ledger["kept"], 0),
            },
        },
        # --- doc_id 取文件名 ---------------------------------------------------
        {
            "id": "X05",
            "category": "retrieval",
            "points": 1,
            "query": "外卖订单的退款申请要先核对什么",
            "top_k": 5,
            "results_count": 5,
            "gold_all": ["KB-174"],
        },
        # --- 问过去的时间，要拿当时有效的那一版 -------------------------------
        {
            "id": "X06",
            "category": "retrieval",
            "points": 1,
            "query": "2026年5月的时候外卖订单的退款期限是多久",
            "top_k": 5,
            "results_count": 5,
            "gold_all": ["KB-141"],
        },
        {
            "id": "X07",
            "category": "retrieval",
            "points": 1,
            "query": "2026年6月的时候充500送多少",
            "top_k": 5,
            "results_count": 5,
            "gold_all": ["KB-151"],
        },
        {
            "id": "X08",
            "category": "retrieval",
            "points": 1,
            # KB-142 现在已废止（被 2026-08-01 的 KB-143 取代），但 7 月时它还有效。
            "query": "今年7月的时候外卖订单多久内可以退款",
            "top_k": 5,
            "results_count": 5,
            "gold_all": ["KB-142"],
        },
    ]

    base = [
        {
            "id": "B01",
            "category": "metrics",
            "points": 1,
            "request": {
                "method": "GET",
                "path": "/api/metrics/summary",
                "params": {"start": "2026-07-01", "end": "2026-07-31"},
            },
            "expect": _metrics_expect(summary(kept, "2026-07-01", "2026-07-31")),
        },
        {
            "id": "B02",
            "category": "metrics",
            "points": 1,
            "request": {
                "method": "GET",
                "path": "/api/metrics/summary",
                "params": {"start": "2026-07-01", "end": "2026-07-31", "store_id": "S02"},
            },
            "expect": _metrics_expect(summary(kept, "2026-07-01", "2026-07-31", store_id="S02")),
        },
        {
            "id": "B03",
            "category": "metrics",
            "points": 1,
            "request": {
                "method": "GET",
                "path": "/api/metrics/daily",
                "params": {"start": "2026-07-04", "end": "2026-07-08"},
            },
            "expect": {},
            "expect_days": _daily_expect(daily(kept, "2026-07-04", "2026-07-08")),
        },
        {
            "id": "B04",
            "category": "retrieval",
            "points": 1,
            "query": "外卖订单多久内可以申请退款",
            "top_k": 5,
            "results_count": 5,
            "gold_all": ["KB-143"],
        },
        {
            "id": "B05",
            "category": "retrieval",
            "points": 1,
            "query": "发票怎么开",
            "top_k": 5,
            "results_count": 5,
            "gold_all": ["KB-161"],
        },
        {
            "id": "B06",
            "category": "retrieval",
            "points": 1,
            "query": "周五晚上营业到几点",
            "top_k": 5,
            "results_count": 5,
            "gold_all": ["KB-162"],
        },
    ]
    extra = _extra_questions(kept)
    return advanced, base, extra


def _extra_questions(kept) -> list[dict]:
    """8 道之外的同类边界：同一订单里混一条零金额、按门店看零金额日、
    跨月问“变过吗”、问明年份/八月该取哪一版。"""
    return [
        {
            "id": "E01",
            "category": "metrics",
            "points": 1,
            "request": {
                "method": "GET",
                "path": "/api/metrics/summary",
                "params": {"start": "2026-07-06", "end": "2026-07-06", "store_id": "S02"},
            },
            "expect": _metrics_expect(
                summary(kept, "2026-07-06", "2026-07-06", store_id="S02")
            ),
        },
        {
            "id": "E02",
            "category": "metrics",
            "points": 1,
            # 2026-07-07 的 R1006 是“一行 30.00 + 一行 0.00”：订单只算 1 单、销量只算 1。
            "request": {
                "method": "GET",
                "path": "/api/metrics/daily",
                "params": {"start": "2026-07-07", "end": "2026-07-07"},
            },
            "expect": {},
            "expect_days": _daily_expect(daily(kept, "2026-07-07", "2026-07-07")),
        },
        {
            "id": "E03",
            "category": "retrieval",
            "points": 1,
            "query": "2026年8月的时候外卖订单多久内可以退款",
            "top_k": 5,
            "results_count": 5,
            "gold_all": ["KB-143"],
        },
        {
            "id": "E04",
            "category": "retrieval",
            "points": 1,
            # 5 月 1 日到 6 月 30 日横跨了 6 月 15 日的换版：两版都算“当时有效”。
            "query": "2026年5月到6月，外卖订单的退款期限变过吗",
            "top_k": 5,
            "results_count": 5,
            "gold_all": ["KB-141", "KB-142"],
        },
        {
            "id": "E05",
            "category": "retrieval",
            "points": 1,
            "query": "2025年的时候外卖订单的退款期限是多久",
            "top_k": 5,
            "results_count": 5,
            "gold_all": ["KB-141"],
        },
    ]


def write_questions(advanced: list[dict], base: list[dict], extra: list[dict]) -> None:
    QUESTIONS_DIR.mkdir(parents=True, exist_ok=True)
    for name, items in (
        ("advanced.jsonl", advanced),
        ("base.jsonl", base),
        ("extra.jsonl", extra),
    ):
        path = QUESTIONS_DIR / name
        with path.open("w", encoding="utf-8") as handle:
            for item in items:
                handle.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="只打印期望值，不写文件")
    args = parser.parse_args()

    rows = HANDCRAFTED + bulk_rows()
    kept, ledger = clean_rows(rows)
    advanced, base, extra = build_questions(kept, ledger)

    print("源明细 %d 行，保留 %d 行（%d 销售 + %d 退款）"
          % (ledger["raw"], ledger["kept"], ledger["sales"], ledger["refund"]))
    for key in sorted(ledger):
        print("  %-12s %d" % (key, ledger[key]))
    print("健康检查期望：kb_docs=%d valid_sales_rows=%d" % (len(KB_DOCS), ledger["kept"]))
    for question in advanced + base + extra:
        if question["category"] == "metrics" and question["expect"]:
            print("%s summary %s -> %s" % (question["id"], question["request"]["params"],
                                           question["expect"]))
        elif question["category"] == "metrics":
            print("%s daily %s -> %d 天" % (question["id"], question["request"]["params"],
                                            len(question["expect_days"])))
    if args.check:
        return 0

    write_data(rows)
    write_kb()
    write_questions(advanced, base, extra)
    print("已写入：%s（数据）、%s（知识库）、%s（题库）" % (DATA_DIR, KB_DIR, QUESTIONS_DIR))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
