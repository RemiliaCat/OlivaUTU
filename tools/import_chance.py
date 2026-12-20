"""将 ChanceCustom v2 的全局纯文本词条转换为一个新的 OlivaUTU 词库。"""

import argparse
import json
from pathlib import Path

from OlivaUTU.data import key_hash, normalize

ESCAPES = {"#zzk": "【", "#yzk": "】", "#fgf": ">=<", "#xh": "*", "#hz": "||", "#jh": "#"}


def convert_entry(key, entry):
    if not isinstance(entry, dict) or entry.get("key") != key or not key.strip():
        raise ValueError("关键词不一致或为空")
    if str(entry.get("division") or "0") not in ("0", "1"):
        raise ValueError("存在分群限制")
    if entry.get("matchType") not in ("full", "contain", "perfix", "prefix"):
        raise ValueError("正则或未知匹配类型")
    value = entry.get("value")
    if not isinstance(value, str) or not value:
        raise ValueError("无有效回复")
    if key.startswith("[初始化") or any(token in value for token in ("【", "】", "[分页]")):
        raise ValueError("初始化、脚本或分页")
    if any(tag in key + value for tag in ("[OP:", "[CQ:")):
        raise ValueError("包含消息码")
    if str(entry.get("matchPlace")) not in ("1", "2", "3"):
        raise ValueError("触发范围无效")
    replies = value.replace("\n", "").split("*")
    for src, dst in ESCAPES.items():
        replies = [r.replace(src, dst) for r in replies]
    return normalize(
        dict(
            keyword=key,
            author=[],
            reply=replies,
            match_type=entry["matchType"],
            match_place=int(entry["matchPlace"]),
            priority=entry.get("priority", 0),
        ),
        pending=False,
    )


def convert(source):
    if (
        not isinstance(source, dict)
        or source.get("dataVersion") != 2
        or not isinstance(source.get("data"), dict)
    ):
        raise ValueError("需要 ChanceCustom v2 的 custom.json")
    scopes = source["data"]
    if not isinstance(scopes.get("unity"), dict):
        raise ValueError("缺少全局词库 data.unity")
    result = {}
    skipped = []
    for scope, entries in scopes.items():
        if scope != "unity" and entries:
            skipped.append(f"账号 {scope} 的专属词库未导入")
    for key, entry in scopes["unity"].items():
        try:
            result[key_hash(key)] = convert_entry(key, entry)
        except ValueError as error:
            skipped.append(f"{key!r} - {error}")
    return {"data": result}, skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        doc, skipped = convert(json.loads(args.source.read_text(encoding="utf-8-sig")))
        for warning in skipped:
            print(f"跳过 {warning}")
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(doc, stream, ensure_ascii=False, indent=4)
        print(f"已转换 {len(doc['data'])} 条，输出至 {args.output}")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
