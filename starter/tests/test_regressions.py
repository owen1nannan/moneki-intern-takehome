"""回归测试：覆盖交接时被假检索、旧缓存和旧口径掩盖的问题。

这些测试全部使用临时数据与临时知识库，不依赖仓库里当前这份
``data/pos.db`` / ``knowledge_base/`` 的具体数字，因此替换数据后仍然成立。
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from kbqa.aliases import AliasTable
from kbqa.chunker import Chunk, chunk_documents
from kbqa.cleaning import build_clean_db
from kbqa.index import BM25Index, build_index, content_key, load_index
from kbqa.loader import load_knowledge_base
from kbqa.retriever import Retriever
from kbqa.service import Service
from kbqa.tools import DataTools
from kbqa.tokenizer import tokenize


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_source_db(path: Path, rows: list[tuple]) -> Path:
    """造一个与 data/pos.db 同结构的最小源库。"""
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


def test_cleaning_dedupes_full_rows_and_keeps_multi_item_orders_and_refunds(tmp_path):
    """KB-001 §3.5 是“所有字段完全相同”才去重，不能按 order_id 去重。"""
    rows = [
        ("A1", "2026-06-01", "S01", "P01", "1", "¥10.00", "现金"),
        ("A1", "2026-06-01", "S01", "P02", "1", "20.00", "现金"),
        ("A1", "2026-06-01", "S01", "P01", "1", "¥10.00", "现金"),  # 完全重复
        ("A1", "2026-06-02", "S01", "P01", "1", "-10.00", "现金"),  # 同订单退款
        ("A3", "2026-06-01", "S01", "P01", "0", "10.00", "现金"),
        ("A4", "not-a-date", "S01", "P01", "1", "10.00", "现金"),
        ("A5", "2026-06-01", "S01", "P01", "1", "", "现金"),
        ("A6", "2026-06-01", "S99", "P01", "1", "10.00", "现金"),
        ("A7", "2026-06-01", "S01", "P99", "1", "10.00", "现金"),
        ("A8", "25-07-2026", " s01 ", " p02 ", "2", "¥30.00", "微信"),
    ]
    source = _make_source_db(tmp_path / "pos.db", rows)
    report = build_clean_db(source, tmp_path / "clean.db")

    assert report.raw_rows == 10
    assert report.kept_rows == 4
    assert report.kept_sales_rows == 3
    assert report.kept_refund_rows == 1
    assert report.removed["6_duplicate_row"] == 1

    conn = sqlite3.connect(tmp_path / "clean.db")
    try:
        cleaned = conn.execute(
            "SELECT order_id, date, store_id, product_id, qty, amount_cents, payment, is_refund "
            "FROM sales_clean ORDER BY date, product_id, amount_cents"
        ).fetchall()
    finally:
        conn.close()

    assert ("A1", "2026-06-01", "S01", "P01", 1, 1000, "现金", 0) in cleaned
    assert ("A1", "2026-06-01", "S01", "P02", 1, 2000, "现金", 0) in cleaned
    assert ("A1", "2026-06-02", "S01", "P01", 1, -1000, "现金", 1) in cleaned
    assert ("A8", "2026-07-25", "S01", "P02", 2, 3000, "微信", 0) in cleaned


def test_summary_and_daily_use_kb001_refund_aware_metrics(tmp_path):
    """KB-001 v3：净营业额含退款，订单数按销售 order_id 去重，销量减退款。"""
    rows = [
        ("A1", "2026-06-01", "S01", "P01", "2", "100.00", "现金"),
        ("A1", "2026-06-01", "S01", "P02", "1", "50.00", "现金"),
        ("A2", "2026-06-01", "S01", "P01", "1", "30.00", "现金"),
        ("A2", "2026-06-02", "S01", "P01", "1", "-30.00", "现金"),
    ]
    source = _make_source_db(tmp_path / "pos.db", rows)
    build_clean_db(source, tmp_path / "clean.db")
    tools = DataTools(tmp_path / "clean.db")
    try:
        summary = tools.query_metrics("2026-06-01", "2026-06-02")
        assert summary["net_revenue"] == 150.0
        assert summary["refund_amount"] == 30.0
        assert summary["orders"] == 2
        assert summary["qty"] == 3
        assert summary["aov"] == 75.0

        daily = tools.daily_metrics("2026-06-01", "2026-06-02")["days"]
        assert daily[0] == {
            "date": "2026-06-01",
            "net_revenue": 180.0,
            "orders": 2,
            "aov": 90.0,
        }
        assert daily[1] == {
            "date": "2026-06-02",
            "net_revenue": -30.0,
            "orders": 0,
            "aov": None,
        }
    finally:
        tools.conn.close()


def test_loader_indexes_txt_and_html_documents(tmp_path):
    """契约要求 md、txt、html 三种格式都能进索引。"""
    kb = tmp_path / "kb"
    _write(
        kb / "handbook" / "KB-001_alpha.md",
        "---\ndoc_id: KB-001\ntitle: Alpha\n---\n\n# Alpha\n\n净营业额怎么算。",
    )
    _write(kb / "notices" / "KB-002_beta.txt", "标题：Beta\n\n退款政策说明。")
    _write(
        kb / "reference" / "KB-003_gamma.html",
        "<html><head><title>Gamma FAQ</title></head>"
        "<body><h1>Gamma</h1><p>发票怎么开。</p></body></html>",
    )
    _write(kb / "README.md", "# 说明\n这不是知识库文档。")

    docs, warnings = load_knowledge_base(kb)
    assert {doc.doc_id for doc in docs} == {"KB-001", "KB-002", "KB-003"}
    assert {doc.fmt for doc in docs} == {"md", "txt", "html"}
    assert any("README" in warning for warning in warnings)


def test_index_keeps_every_chunk(tmp_path):
    """索引不能按 doc_id 只保留一个片段，长文档的后半段也要能检索。"""
    kb = tmp_path / "kb"
    body = "\n\n".join(
        "第%d节 " % index + "退款申请需要在订单送达后二十四小时内提交。" * 20
        for index in range(1, 6)
    )
    _write(
        kb / "KB-001_refund.md",
        "---\ndoc_id: KB-001\ntitle: 退款政策\n---\n\n# 退款政策\n\n" + body,
    )
    _write(
        kb / "KB-002_other.md",
        "---\ndoc_id: KB-002\ntitle: 其他\n---\n\n员工排班与考勤。",
    )

    docs, _ = load_knowledge_base(kb)
    expected_chunks = chunk_documents(docs)
    index = build_index(kb)

    assert len(expected_chunks) > len(docs)
    assert len(index.chunks) == len(expected_chunks)
    assert len({chunk.chunk_id for chunk in index.chunks}) == len(index.chunks)


def test_index_cache_invalidates_when_kb_content_changes(tmp_path):
    """缓存键必须包含知识库内容；新增/修改文档后不能继续用旧索引。"""
    kb = tmp_path / "kb"
    _write(
        kb / "KB-001_a.md",
        "---\ndoc_id: KB-001\ntitle: A\n---\n\n退款政策。",
    )
    cache = tmp_path / "index.json"

    first = load_index(kb, cache)
    assert set(first.docs_meta) == {"KB-001"}
    key_before = content_key(kb)

    _write(
        kb / "KB-002_b.md",
        "---\ndoc_id: KB-002\ntitle: B\n---\n\n会员储值。",
    )
    key_after = content_key(kb)
    assert key_before != key_after

    second = load_index(kb, cache)
    assert set(second.docs_meta) == {"KB-001", "KB-002"}


def test_tokenizer_splits_chinese_into_bigrams():
    """中文没有空格，按空白切词会让 BM25 永远撞不上。"""
    tokens = tokenize("净营业额怎么算")
    assert "净营" in tokens
    assert "营业" in tokens
    assert "业额" in tokens
    assert "净营业额怎么算" not in tokens
    assert tokenize("Super Souper 2026") == ["super", "souper", "2026"]


def test_real_retrieval_finds_chinese_policy_document(tmp_path):
    """真实检索（不是 conftest 里的固定返回）要能命中中文文档。"""
    kb = tmp_path / "kb"
    _write(
        kb / "KB-001_unrelated.md",
        "---\ndoc_id: KB-001\ntitle: 排班\n---\n\n员工排班与考勤制度。",
    )
    _write(
        kb / "KB-002_policy.md",
        "---\ndoc_id: KB-002\ntitle: 指标口径\n---\n\n"
        "净营业额按销售金额减退款金额计算，营业额与退款都要计入。",
    )

    index = build_index(kb)
    retriever = Retriever(index, date(2026, 9, 1))
    result = retriever.search("净营业额怎么算", top_k=2)

    assert result.hits
    assert result.hits[0].doc_id == "KB-002"


def test_health_counts_indexed_documents_not_files(tmp_path):
    """health.kb_docs 是实际进入索引的文档数，不是目录里的文件数。"""
    kb = tmp_path / "kb"
    _write(kb / "KB-001_a.md", "---\ndoc_id: KB-001\ntitle: A\n---\n\ntext")
    _write(kb / "KB-002_b.md", "---\ndoc_id: KB-002\ntitle: B\n---\n\ntext")
    _write(kb / "README.md", "说明")

    service = Service.__new__(Service)
    service.settings = SimpleNamespace(kb_dir=kb, llm_mode="mock", today=date(2026, 9, 1))
    service.index = SimpleNamespace(
        docs_meta={"KB-001": {}, "KB-002": {}},
        chunks=[object(), object()],
        key="k" * 64,
        warnings=[],
    )
    service.tools = SimpleNamespace(
        cleaning_report=lambda: {},
        valid_sales_rows=lambda: 7,
    )
    service.data_period = {"start": "2026-05-01", "end": "2026-08-31"}

    health = service.health()
    assert health["kb_docs"] == 2
    assert health["kb_chunks"] == 2
    assert health["valid_sales_rows"] == 7


def test_retriever_fills_top_k_with_distinct_documents_first():
    """top_k 补位时先给没出现过的文档，不让一篇长文档占满所有名额。"""
    chunks = [
        Chunk(
            doc_id="KB-001",
            chunk_id="KB-001#1",
            text="refund alpha",
            source_text="refund alpha",
        ),
        Chunk(
            doc_id="KB-001",
            chunk_id="KB-001#2",
            text="refund beta",
            source_text="refund beta",
        ),
        Chunk(
            doc_id="KB-001",
            chunk_id="KB-001#3",
            text="refund gamma",
            source_text="refund gamma",
        ),
        Chunk(
            doc_id="KB-002",
            chunk_id="KB-002#1",
            text="unrelated",
            source_text="unrelated",
        ),
        Chunk(
            doc_id="KB-003",
            chunk_id="KB-003#1",
            text="unrelated",
            source_text="unrelated",
        ),
    ]
    docs_meta = {
        "KB-001": {"title": "A", "status": "现行"},
        "KB-002": {"title": "B", "status": "现行"},
        "KB-003": {"title": "C", "status": "现行"},
    }
    index = BM25Index(
        chunks,
        docs_meta,
        AliasTable(),
        "test",
        [],
        {
            "KB-001": "refund alpha refund beta refund gamma",
            "KB-002": "unrelated",
            "KB-003": "unrelated",
        },
    )
    retriever = Retriever(index, date(2026, 9, 1))
    result = retriever.search("refund", top_k=3)

    assert len(result.hits) == 3
    assert {hit.doc_id for hit in result.hits} == {"KB-001", "KB-002", "KB-003"}


def test_rebuild_command_forces_index_rebuild(tmp_path, monkeypatch):
    """重建命令不能复用旧缓存，必须把 rebuild=True 传给 load_index。"""
    from kbqa import rebuild

    settings = SimpleNamespace(
        data_dir=tmp_path,
        kb_dir=tmp_path / "kb",
        source_db=tmp_path / "pos.db",
        clean_db=tmp_path / "clean.db",
        index_path=tmp_path / "index.json",
    )
    (tmp_path / "kb").mkdir()

    class Report:
        def as_dict(self):
            return {}

    class Index:
        docs_meta = {}
        chunks = []
        key = "k" * 64
        warnings = []

    calls = {}

    def fake_load_index(kb_dir, index_path, rebuild=False):
        calls["rebuild"] = rebuild
        return Index()

    monkeypatch.setattr(rebuild, "load_settings", lambda: settings)
    monkeypatch.setattr(rebuild, "build_clean_db", lambda source, target: Report())
    monkeypatch.setattr(rebuild, "load_index", fake_load_index)

    assert rebuild.main() == 0
    assert calls["rebuild"] is True
