"""第二轮反馈的三类问题的最小复现：自己造一份数据和一份知识库，跑一遍四个接口。

不碰仓库里的 ``data/`` 与 ``knowledge_base/``：所有文件都写在一个临时目录里，
再通过 ``Settings`` 把服务指向那里。脚本内部走的是与 HTTP 相同的
``Service.health / metrics_summary / metrics_daily / retrieve``。

用法（在 ``starter/`` 下）：

    python scripts/repro_round2.py            # 写临时目录并打印结果
    python scripts/repro_round2.py --keep     # 保留临时目录，便于手查

修复前后的输出现状可以直接对比：

    修复前 kept_rows=9、valid_sales_rows=9，只有零金额明细的 2026-07-02 有 3 单；
    doc_id 取文件头变成 KB-047；问 2026 年 5 月拿到的是 KB-013。
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kbqa import config  # noqa: E402
from kbqa.config import Settings  # noqa: E402
from kbqa.service import Service  # noqa: E402

TODAY = date(2026, 9, 1)

#: 一份带零金额明细、重复行、脏外键、两种日期格式的最小 POS 导出。
SALES = [
    ("B100", "2026-07-01", "S01", "P01", "2", "40.00", "微信"),
    ("B100", "2026-07-01", "S01", "P02", "1", "20.00", "微信"),   # 多商品订单
    ("B105", "2026-07-01", "S01", "P02", "1", "¥30.00", "现金"),
    ("B105", "2026-07-01", "S01", "P02", "1", "¥30.00", "现金"),  # 完全重复
    ("B111", "01-07-2026", "S01", "P01", "1", "10.00", "现金"),   # 日在前
    ("B101", "2026-07-02", "S01", "P01", "1", "0.00", "现金"),    # 零金额
    ("B102", "2026-07-02", "S01", "P02", "2", "¥0.00", "支付宝"),  # 零金额
    ("B103", "2026-07-02", " s02 ", "p02 ", "1", "0", "现金"),    # 零金额 + 可恢复写法
    ("B112", "2026-07-02", "S02", "P01", "3", " ¥0.00 ", "现金"),  # 零金额
    ("B104", "2026-07-03", "S01", "P01", "1", "-20.00", "微信"),  # 退款
    ("B106", "not-a-date", "S01", "P01", "1", "10.00", "现金"),
    ("B107", "2026-07-01", "S01", "P01", "1", "   ", "现金"),
    ("B108", "2026-07-01", "S01", "P01", "0", "10.00", "现金"),
    ("B109", "2026-07-01", "S99", "P01", "1", "10.00", "现金"),
    ("B110", "2026-07-01", "S01", "P99", "1", "10.00", "现金"),
]

REFUND_V1 = """---
doc_id: KB-012
title: 退款政策 v1
type: 政策
status: 已废止
effective_from: 2025-10-01
superseded_by: KB-013
updated_at: 2026-06-15
---

# 退款政策 v1

## 三、时限

外卖订单在订单送达后 48 小时内可以申请退款，逾期不再受理。
"""

REFUND_V2 = """---
doc_id: KB-013
title: 退款政策 v2
type: 政策
status: 现行
effective_from: 2026-06-15
updated_at: 2026-06-15
---

# 退款政策 v2

## 三、时限

外卖订单在订单送达后 24 小时内可以申请退款，逾期不再受理。
"""

MEMBER_V1 = """---
doc_id: KB-010
title: 会员储值政策 v1
type: 政策
status: 已废止
effective_from: 2026-01-01
superseded_by: KB-011
updated_at: 2026-07-01
---

# 会员储值政策 v1

## 充值赠送

单笔充值 500 元送 50 元。
"""

MEMBER_V2 = """---
doc_id: KB-011
title: 会员储值政策 v2
type: 政策
status: 现行
effective_from: 2026-07-01
updated_at: 2026-06-24
---

# 会员储值政策 v2

## 充值赠送

单笔充值 500 元送 80 元。
"""

#: 文件名是 KB-074，文件头却写着 KB-047：契约 §0 要求以文件名为准。
MISNUMBERED_NOTICE = """---
doc_id: KB-047
title: 退款政策补充说明
type: 通知
status: 现行
effective_from: 2026-08-20
updated_at: 2026-08-20
---

# 退款政策补充说明

门店遇到外卖订单的退款申请时，先核对送达时间，再按现行退款政策处理。
"""

QUERIES = [
    ("2026年5月的时候外卖订单的退款期限是多久", "KB-012"),
    ("2026年6月的时候充500送多少", "KB-010"),
    ("外卖订单退款申请补充说明", "KB-074"),
]


def build_dataset(root: Path) -> tuple[Path, Path]:
    data_dir = root / "data"
    kb_dir = root / "knowledge_base"
    data_dir.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(data_dir / "pos.db")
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
        conn.executemany(
            "INSERT INTO stores VALUES (?,?,?,?)",
            [("S01", "一号店", "主食", "上海"), ("S02", "二号店", "轻食", "上海")],
        )
        conn.executemany(
            "INSERT INTO products VALUES (?,?,?,?)",
            [("P01", "拉面", "主食", 10.0), ("P02", "米饭", "主食", 20.0)],
        )
        conn.executemany("INSERT INTO sales VALUES (?,?,?,?,?,?,?)", SALES)
        conn.commit()
    finally:
        conn.close()

    for relative, text in (
        ("policies/KB-012_退款政策_v1.md", REFUND_V1),
        ("policies/KB-013_退款政策_v2.md", REFUND_V2),
        ("policies/KB-010_会员储值政策_v1.md", MEMBER_V1),
        ("policies/KB-011_会员储值政策_v2.md", MEMBER_V2),
        ("notices/KB-074_退款政策补充说明.md", MISNUMBERED_NOTICE),
        ("README.md", "# 知识库目录说明\n\n本文件不编号，不是知识库文档。\n"),
    ):
        path = kb_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return data_dir, kb_dir


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", action="store_true", help="保留临时目录")
    parser.add_argument("--out", default=None, help="指定工作目录")
    args = parser.parse_args()

    root = Path(args.out) if args.out else Path(tempfile.mkdtemp(prefix="round2-repro-"))
    data_dir, kb_dir = build_dataset(root)

    # 索引缓存也落在临时目录里，不写仓库的 starter/.cache/。
    config.PROJECT_DIR = root
    settings = Settings(
        data_dir=data_dir,
        kb_dir=kb_dir,
        var_dir=root / "var",
        today=TODAY,
        llm_base_url="",
        llm_api_key="",
        llm_model="",
        llm_timeout=120.0,
        chat_budget=150.0,
    )
    service = Service(settings)

    health = service.health()
    print("工作目录：%s" % root)
    print(
        "health: kb_docs=%s kb_chunks=%s valid_sales_rows=%s"
        % (health["kb_docs"], health["kb_chunks"], health["valid_sales_rows"])
    )
    print("cleaning: %s" % health["cleaning_report"])
    print("summary: %s" % service.metrics_summary("2026-07-01", "2026-07-03"))
    for day in service.metrics_daily("2026-07-01", "2026-07-03")["days"]:
        print("daily: %s" % day)
    for query, expected in QUERIES:
        got = [item["doc_id"] for item in service.retrieve(query, 5)["results"]]
        mark = "OK " if expected in got else "BAD"
        print("%s %s -> %s（期望含 %s）" % (mark, query, got, expected))

    if not args.keep and not args.out:
        import shutil

        shutil.rmtree(root, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
