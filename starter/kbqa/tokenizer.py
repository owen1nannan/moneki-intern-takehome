"""分词。"""

from __future__ import annotations

import re
import unicodedata

#: 分词规则变了，索引缓存必须失效。
TOKENIZER_VERSION = "tokenizer-3"

#: 中日韩统一表意文字（含扩展 A 与兼容区）。
_CJK = "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
_CJK_RUN = re.compile("[%s]+" % _CJK)
_ASCII_WORD = re.compile(r"[a-z0-9]+")

#: 中文里几乎不携带信息的字。只用在“查询覆盖率”上，索引照常保留全部词。
STOP_CHARS = frozenset("的了吗呢是在有和与及或就都也还把被给对从向于个些这那哪什么怎样如何多少几请帮我你他它可以能要想会一下少吧啊呀们么样过得着为所")
STOP_WORDS = frozenset("the a an of to in is are and or for on at it this that how what".split())


def normalise(text: str) -> str:
    """全角转半角、统一大小写，比较与分词都走这一层。"""
    return unicodedata.normalize("NFKC", text or "").lower()


def tokenize(text: str) -> list[str]:
    """中文按二元组、英文与数字按词切分，直接喂给 BM25。

    中文没有空格，按空白切会把整句当成一个词，BM25 就永远撞不上。
    二元组（“净营”“营业”“业额”）既能保留词组搭配，又不依赖外部词典。
    """
    lowered = normalise(text)
    tokens: list[str] = []
    cursor = 0
    for match in _CJK_RUN.finditer(lowered):
        tokens.extend(_ASCII_WORD.findall(lowered[cursor : match.start()]))
        run = match.group(0)
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[index : index + 2] for index in range(len(run) - 1))
        cursor = match.end()
    tokens.extend(_ASCII_WORD.findall(lowered[cursor:]))
    return tokens


def content_tokens(text: str) -> list[str]:
    """去掉虚词之后的查询词，用来算“这个问题被文档覆盖了多少”。"""
    kept = []
    for token in tokenize(text):
        if token in STOP_WORDS:
            continue
        if all(char in STOP_CHARS for char in token):
            continue
        kept.append(token)
    return kept
