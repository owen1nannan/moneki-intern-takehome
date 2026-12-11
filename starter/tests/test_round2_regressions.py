"""第二轮反馈的回归测试：零金额明细、doc_id 来源、历史时点取版本。

与 ``test_regressions.py`` 一样，全部使用临时源库与临时知识库，
不依赖仓库里当前这份 ``data/pos.db`` / ``knowledge_base/`` 的数字，
所以换成评测用的第三份数据后仍然成立。
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from kbqa.cleaning import build_clean_db
from kbqa.index import build_index
from kbqa.loader import load_knowledge_base
from kbqa.retriever import Retriever
from kbqa.service import Service
from kbqa.timeparse import parse_time
from kbqa.tools import DataTools

TODAY = date(2026, 9, 1)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_source_db(path: Path, rows: list[tuple]) -> Path:
    """与 data/pos.db 同结构的最小源库。"""
    conn = sqlite3.connect(path)
    try:
        conn.executescript(
            """
            CREATE TABLE stores (
                store_id TEXT PRIMARY KEY, store_name TEXT,
                category TEXT, district TEXT
            );
            CREATE TABLE products (
                product_id TEXT PRIMARY KEY, product_name TEXT,
                product_category TEXT, unit_price REAL
            );
            CREATE TABLE sales (
                order_id TEXT, date TEXT, store_id TEXT, product_id TEXT,
                qty TEXT, amount TEXT, payment TEXT
            );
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
        conn.executemany("INSERT INTO sales VALUES (?,?,?,?,?,?,?)", rows)
        conn.commit()
    finally:
        conn.close()
    return path


#: 一张只有零金额明细的订单，外加一条有金额的销售和一条退款。
ZERO_AMOUNT_ROWS = [
    ("Z1", "2026-06-01", "S01", "P01", "1", "0.00", "现金"),
    ("Z2", "2026-06-02", "S01", "P02", "3", "¥0.00", "微信"),
    ("Z3", "2026-06-03", "S01", "P01", "2", "0", "现金"),
    ("A1", "2026-06-01", "S01", "P01", "2", "100.00", "现金"),
    ("A2", "2026-06-04", "S01", "P01", "1", "30.00", "现金"),
    ("A2", "2026-06-05", "S01", "P01", "1", "-30.00", "现金"),
]


def test_zero_amount_rows_are_neither_sales_nor_refund_rows(tmp_path):
    """KB-001 §4：销售行 amount > 0、退款行 amount < 0。

    金额为 0 的明细两类都不属于，契约 §1 的 ``valid_sales_rows`` 只统计这两类，
    所以它不能进入清洗表：一旦进了，订单数、销量、按天客单价都会跟着错。
    """
    source = _make_source_db(tmp_path / "pos.db", ZERO_AMOUNT_ROWS)
    report = build_clean_db(source, tmp_path / "clean.db")

    assert report.kept_rows == 3
    assert report.kept_sales_rows == 2
    assert report.kept_refund_rows == 1
    assert report.removed["2b_zero_amount"] == 3

    tools = DataTools(tmp_path / "clean.db")
    try:
        assert tools.valid_sales_rows() == 3

        summary = tools.query_metrics("2026-06-01", "2026-06-05")
        assert summary["net_revenue"] == 100.0
        assert summary["refund_amount"] == 30.0
        assert summary["orders"] == 2
        assert summary["qty"] == 2
        assert summary["aov"] == 50.0

        daily = {day["date"]: day for day in tools.daily_metrics("2026-06-01", "2026-06-05")["days"]}
        assert daily["2026-06-01"]["orders"] == 1
        assert daily["2026-06-01"]["aov"] == 100.0
        # 只有零金额明细的日期：没有订单，也就没有客单价。
        assert daily["2026-06-02"] == {
            "date": "2026-06-02",
            "net_revenue": 0.0,
            "orders": 0,
            "aov": None,
        }
        assert daily["2026-06-03"] == {
            "date": "2026-06-03",
            "net_revenue": 0.0,
            "orders": 0,
            "aov": None,
        }
    finally:
        tools.close()


def test_doc_id_comes_from_filename_not_from_front_matter(tmp_path):
    """契约 §0：doc_id 指知识库文件名开头的编号。

    文件头写错编号（KB-074 的文件头写 doc_id: KB-047）时，以文件名为准；
    编号冲突的文件才需要跳过，编号不同的两份都要留在索引里。
    """
    kb = tmp_path / "kb"
    _write(
        kb / "notices" / "KB-074_退款政策补充说明.md",
        "---\ndoc_id: KB-047\ntitle: 退款政策补充说明\n"
        "type: 通知\nstatus: 现行\neffective_from: 2026-08-20\n---\n\n"
        "# 退款政策补充说明\n\n外卖订单的退款申请期限补充说明。",
    )
    _write(
        kb / "reference" / "KB-047_供应商名录.md",
        "---\ndoc_id: KB-047\ntitle: 供应商名录\ntype: 参考\nstatus: 现行\n---\n\n"
        "# 供应商名录\n\n三文鱼由哪家供应商提供。",
    )

    documents, warnings = load_knowledge_base(kb)
    assert {document.doc_id for document in documents} == {"KB-074", "KB-047"}
    assert any("KB-047" in warning and "KB-074" in warning for warning in warnings)

    index = build_index(kb)
    service = Service.__new__(Service)
    service.settings = SimpleNamespace(today=TODAY)
    service.index = index
    service.retriever = Retriever(index, TODAY)

    results = service.retrieve("外卖订单的退款申请期限", 5)["results"]
    top = results[0]
    assert top["doc_id"] == "KB-074"
    assert top["chunk_id"].startswith("KB-074#")


#: 退款政策 v1：2025-10-01 起，48 小时。
_REFUND_V1 = """---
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

#: 退款政策 v2：2026-06-15 起，24 小时。
_REFUND_V2 = """---
doc_id: KB-013
title: 退款政策 v2
type: 政策
status: {status}
effective_from: 2026-06-15
{superseded}updated_at: 2026-06-15
---

# 退款政策 v2

## 三、时限

外卖订单在订单送达后 24 小时内可以申请退款，逾期不再受理。
"""

#: 退款政策 v3：2026-08-01 起，7 天。
_REFUND_V3 = """---
doc_id: KB-017
title: 退款政策 v3
type: 政策
status: 现行
effective_from: 2026-08-01
updated_at: 2026-07-20
---

# 退款政策 v3

## 三、时限

外卖订单在订单送达后 7 天内可以申请退款，逾期不再受理。
"""

_MEMBER_V1 = """---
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

_MEMBER_V2 = """---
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


def _policy_kb(root: Path, superseded_v2: bool = False) -> Path:
    """两版退款政策 + 两版储值政策；``superseded_v2`` 时再加一个 v3。"""
    _write(root / "policies" / "KB-012_退款政策_v1.md", _REFUND_V1)
    _write(
        root / "policies" / "KB-013_退款政策_v2.md",
        _REFUND_V2.format(
            status="已废止" if superseded_v2 else "现行",
            superseded="superseded_by: KB-017\n" if superseded_v2 else "",
        ),
    )
    _write(root / "policies" / "KB-010_会员储值政策_v1.md", _MEMBER_V1)
    _write(root / "policies" / "KB-011_会员储值政策_v2.md", _MEMBER_V2)
    if superseded_v2:
        _write(root / "policies" / "KB-017_退款政策_v3.md", _REFUND_V3)
    return root


def _service(kb: Path) -> Service:
    index = build_index(kb)
    service = Service.__new__(Service)
    service.settings = SimpleNamespace(today=TODAY)
    service.index = index
    service.retriever = Retriever(index, TODAY)
    return service


def _doc_ids(service: Service, query: str) -> list[str]:
    return [result["doc_id"] for result in service.retrieve(query, 5)["results"]]


def test_past_date_query_returns_the_version_effective_then(tmp_path):
    """知识库 README §二.4：查“当时有效”的规定，看各版本的生效日期。

    问 2026 年 5 月的退款时限，当时有效的是 KB-012；问 6 月，是 KB-013。
    """
    service = _service(_policy_kb(tmp_path / "kb"))

    assert "KB-012" in _doc_ids(service, "2026年5月的时候外卖订单的退款期限是多久")
    assert "KB-013" in _doc_ids(service, "2026年6月的时候外卖订单多久内可以退款")
    # 只写了年份、没写月份时，按那一整年判断（否则“2025 年”会被当成今天）。
    assert "KB-012" in _doc_ids(service, "2025年的时候外卖订单的退款期限是多久")

    # 问 6 月的储值赠送，当时有效的是 v1（KB-010），不是 7 月才生效的 v2。
    assert "KB-010" in _doc_ids(service, "2026年6月的时候充500送多少")
    # 没有时间点的问句仍按“今天”判断，取现行版本。
    assert "KB-011" in _doc_ids(service, "现在单笔充值 500 送多少")


def test_past_date_query_keeps_a_version_that_was_superseded_later(tmp_path):
    """KB-013 被 v3 取代后，问“今年 7 月”仍要取回 KB-013（当时它还有效）。"""
    service = _service(_policy_kb(tmp_path / "kb", superseded_v2=True))

    july = _doc_ids(service, "今年7月的时候外卖订单多久内可以退款")
    assert "KB-013" in july
    assert "KB-017" not in july

    may = _doc_ids(service, "2026年5月的时候外卖订单的退款期限是多久")
    assert "KB-012" in may

    # “现在”（契约的今天 2026-09-01）问的是 v3。
    assert "KB-017" in _doc_ids(service, "外卖订单多久内可以申请退款")


def test_queried_period_keeps_every_version_in_force(tmp_path):
    """问一段横跨换版的时间时，这段时间里先后有效的两版都算“当时有效”。"""
    service = _service(_policy_kb(tmp_path / "kb", superseded_v2=True))

    spanning = _doc_ids(service, "2026年5月到6月，外卖订单的退款期限变过吗")
    assert "KB-012" in spanning     # 2025-10-01 至 2026-06-15 有效
    assert "KB-013" in spanning     # 2026-06-15 至 2026-08-01 有效

    # 只问 5 月时，6 月 15 日才生效的那一版不该在场。
    assert "KB-013" not in _doc_ids(service, "2026年5月的时候外卖订单的退款期限是多久")


@pytest.mark.parametrize(
    "query, present, absent",
    [
        # 换版前一天：还是 v1
        ("2026年6月14日的时候外卖订单的退款期限是多久", {"KB-012"}, {"KB-013"}),
        # 换版当天：v1 的有效区间是 [2025-10-01, 2026-06-15)，当天起就是 v2
        ("2026年6月15日的时候外卖订单的退款期限是多久", {"KB-013"}, {"KB-012"}),
        # 区间终点正好是换版日：v1 在最后一天仍有效，两版都在场
        ("2026年5月15日到2026年6月15日，外卖订单的退款期限变过吗", {"KB-012", "KB-013"}, set()),
        # 区间起点正好是换版日：v1 在第一天就已被取代
        ("2026年6月15日到2026年7月31日，外卖订单的退款期限变过吗", {"KB-013"}, {"KB-012"}),
    ],
)
def test_version_boundaries_follow_half_open_intervals(tmp_path, query, present, absent):
    """端点规则：有效期按 `[生效日, 换版日)` 算，问句区间两端都含。

    这四条就是 `docs/VERSION_RULES.md` 第 4.1 节那张端点表，改规则时先让它红。
    """
    service = _service(_policy_kb(tmp_path / "kb"))
    got = set(_doc_ids(service, query))
    assert present <= got
    assert not (absent & got)


def test_bound_words_move_the_judgement_day():
    """“X 之前 / X 之后”要挪一天，而且不能被当成“从今天起往后”。"""
    before = parse_time("2026年6月15日之前外卖订单多久内可以退款", TODAY)
    assert (before.bound, before.as_of, before.future) == ("before", date(2026, 6, 14), False)

    after = parse_time("2026年6月15日之后外卖订单多久内可以退款", TODAY)
    assert (after.bound, after.as_of, after.future) == ("after", date(2026, 6, 16), False)

    # 月份当边界时，判的是这段时间起点之前一天
    month = parse_time("2025年10月之前外卖订单多久内可以退款", TODAY)
    assert (month.bound, month.as_of) == ("before", date(2025, 9, 30))

    # 没有日期的“以后”仍按“从今天往后”处理
    assert parse_time("以后怎么办", TODAY).future is True


def test_before_after_pick_the_right_side_of_the_switch(tmp_path):
    """换版日是 2026-06-15：之前取 KB-012，之后取 KB-013，两个方向都不能含糊。"""
    service = _service(_policy_kb(tmp_path / "kb"))

    before = _doc_ids(service, "2026年6月15日之前外卖订单的退款期限是多久")
    assert "KB-012" in before
    assert "KB-013" not in before

    after = _doc_ids(service, "2026年6月15日之后外卖订单的退款期限是多久")
    assert "KB-013" in after
    assert "KB-012" not in after


def test_doc_id_accepts_lowercase_filename_prefix(tmp_path):
    """文件名写成 `kb-074_…` 也按 `KB-074` 认；文档里不能因此少一份。"""
    kb = tmp_path / "kb"
    _write(
        kb / "notices" / "kb-074_退款政策补充说明.md",
        "---\ndoc_id: KB-074\ntitle: 退款政策补充说明\ntype: 通知\n---\n\n外卖订单的退款补充说明。",
    )

    documents, warnings = load_knowledge_base(kb)
    assert [document.doc_id for document in documents] == ["KB-074"]
    assert warnings == []
