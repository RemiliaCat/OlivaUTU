"""只解析消息，不访问磁盘、网络或 OlivOS 全局对象。"""

import re

SUBMIT = re.compile(r"^[./。](?:投稿|submit|sbm)(.*)$", re.I | re.S)
REVIEW = re.compile(r"^[./。](pass|adopt|采纳|通过|no|reject|拒绝)(\s*\S+)$", re.I)
GET_HASH = re.compile(r"^[./。]gethash\s*(.+)$", re.I | re.S)
AT = re.compile(r"^\[(?:CQ:at,qq|OP:at,id)=([^,\]]+)(?:,[^\]]*)?\]\s*")
TOKEN = re.compile(r"\[(?:OP|CQ):[^\]]*\]|\\[-|\\]|[-|]")
MODES = ("full", "contain", "prefix", "perfix")


def strip_leading_bot_at(message, bot_id):
    message = message.strip()
    at = AT.match(message)
    return message[at.end() :] if at and at[1] == str(bot_id) else message


def _fields(body):
    """首个连字符分隔关键词，只有末尾已知模式才消耗另一个连字符。"""
    parts = [""]
    last_dash = None
    start = 0
    for token in TOKEN.finditer(body):
        parts[-1] += body[start : token.start()]
        start = token.end()
        value = token[0]
        if value == "-" and len(parts) == 1:
            parts.append("")
        elif value == "|" and len(parts) > 1:
            parts.append("")
            last_dash = None
        else:
            if value == "-":
                last_dash = len(parts[-1])
            parts[-1] += value[1:] if value.startswith("\\") else value
    parts[-1] += body[start:]
    mode = "full"
    if last_dash is not None:
        suffix = parts[-1][last_dash + 1 :].strip().lower()
        if suffix in MODES:
            mode = "prefix" if suffix == "perfix" else suffix
            parts[-1] = parts[-1][:last_dash]
    return parts[0].strip(), [p.strip() for p in parts[1:] if p.strip()], mode


def parse_sbm_cmd(msg):
    match = SUBMIT.match(msg.strip())
    if not match:
        return None
    body = match[1].strip()
    sub = re.fullmatch(r"(del|show)(?:\s+(\S+)|([a-f0-9]{32}))", body, re.I)
    if sub:
        return {"action": sub[1].lower(), "key_hash": (sub[2] or sub[3]).lower()}
    preview = re.fullmatch(r"pending\s+([a-f0-9-]{36})", body, re.I)
    if preview:
        return {"action": "preview", "uuid": preview[1].lower()}
    page = re.fullmatch(r"(list|pending)(?:\s+([1-9][0-9]{0,8}))?", body, re.I)
    if page:
        return {"action": page[1].lower(), **({"page": int(page[2])} if page[2] else {})}
    body = re.sub(r"^add\s+", "", body, count=1, flags=re.I)
    keyword, replies, mode = _fields(body)
    if keyword and replies:
        return {"action": "add", "keyword": keyword, "reply": replies, "match_type": mode}
    if not body or body.lower().split()[0] in ("help", "add", "list", "show", "del", "pending"):
        return {"action": "help"}
    return None


def parse_rev_cmd(msg):
    match = REVIEW.match(msg.strip())
    if match:
        # 英文紧凑写法只接受 UUID，避免 /notice 等其他插件命令被 /no 捕获。
        if (
            match[1].isascii()
            and not match[2][0].isspace()
            and not re.fullmatch(r"[\da-fA-F-]{36}", match[2])
        ):
            return None
        reject = match[1].lower() in ("no", "reject", "拒绝")
        return {"action": "reject" if reject else "pass", "uuid": match[2].strip().lower()}
    return None
