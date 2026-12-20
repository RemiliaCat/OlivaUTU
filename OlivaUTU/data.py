"""兼容 0.0.4 的词条与投稿。匹配时只访问内存，词条更新后重建索引。"""

import hashlib

GROUP, PRIVATE = 1, 2


def key_hash(keyword):
    # 旧版 /getHash 与 custom.json 的公开标识符。
    return hashlib.md5(keyword.encode("utf-8")).hexdigest()


def normalize(unit, pending):
    if (
        not isinstance(unit, dict)
        or not isinstance(unit.get("keyword"), str)
        or not unit["keyword"].strip()
    ):
        raise ValueError("缺少关键词")
    replies = unit.get("reply")
    if isinstance(replies, str):
        replies = [replies]
    if (
        not isinstance(replies, list)
        or not replies
        or not all(isinstance(r, str) and r.strip() for r in replies)
    ):
        raise ValueError("无效的回复列表")
    author = unit.get("author", [])
    if pending:
        if type(author) not in (str, int):
            raise ValueError("投稿缺少作者")
        author = str(author)
    else:
        if not isinstance(author, list):
            author = [author]
        author = [str(a) for a in author]
    mode = unit.get("match_type", "full")
    if mode == "perfix":
        mode = "prefix"
    place = unit.get("match_place", GROUP | PRIVATE)
    priority = unit.get("priority", 0)
    if mode not in ("full", "contain", "prefix"):
        raise ValueError("无效的匹配方式")
    if type(priority) is not int or type(place) is not int or place not in (1, 2, 3):
        raise ValueError("无效的 priority 或 match_place")
    return dict(
        unit, author=author, reply=replies, match_type=mode, match_place=place, priority=priority
    )


class ModeConflict(ValueError):
    pass


def merge(old, submission):
    if old and (
        old["match_type"] != submission["match_type"] or old["keyword"] != submission["keyword"]
    ):
        raise ModeConflict()
    unit = old or dict(submission, author=[], reply=[])
    authors = list(unit["author"])
    if submission["author"] not in authors:
        authors.append(submission["author"])
    # 保留旧词条的优先级和触发范围，以及原有重复回复的抽样权重。
    replies = list(unit["reply"])
    for reply in submission["reply"]:
        if reply not in replies:
            replies.append(reply)
    return dict(unit, author=authors, reply=replies)


def rank(unit):
    # 优先级小的先匹配。同优先级下，完整 > 前缀 > 包含，再优先较长的关键词。
    return (
        unit["priority"],
        ("full", "prefix", "contain").index(unit["match_type"]),
        -len(unit["keyword"]),
        unit["keyword"],
    )


class Index:
    def __init__(self, entries):
        self.exact = {}
        partial = []
        for unit in entries.values():
            if unit["match_type"] == "full":
                self.exact[unit["keyword"]] = unit
            else:
                partial.append(unit)
        self.partial = sorted(partial, key=rank)

    def match(self, message, place):
        exact = self.exact.get(message)
        if exact and not exact["match_place"] & place:
            exact = None
        for unit in self.partial:
            if exact and unit["priority"] >= exact["priority"]:
                break
            if not unit["match_place"] & place:
                continue
            key = unit["keyword"]
            if message.startswith(key) or (unit["match_type"] == "contain" and key in message):
                return unit
        return exact
