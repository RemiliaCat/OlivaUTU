"""消息路由与审核流程。仅在普通消息命中词条后阻断后续插件。"""

import random

from . import config, images
from .commands import GET_HASH, parse_rev_cmd, parse_sbm_cmd, strip_leading_bot_at
from .config import render
from .data import GROUP, PRIVATE, ModeConflict, key_hash
from .store import ExternalEdit


def handle(event, store, group):
    conf = store.conf
    user = str(event.data.user_id)
    if not config.allowed(conf, group, event.data.group_id if group else user):
        return
    message = strip_leading_bot_at(event.data.message, event.bot_info.id)
    cmd = parse_sbm_cmd(message) or parse_rev_cmd(message)
    if cmd:
        try:
            _dispatch(event, store, conf, user, group, cmd)
        except ModeConflict:
            event.reply(render(conf, "MODE_CONFLICT"))
        except images.ImageError as error:
            event.reply(str(error))
        except ExternalEdit as error:
            store.log(3, str(error))
            event.reply("词库文件已在外部修改，请联系管理员检查并重载。")
        except OSError as error:
            store.log(4, f"OlivaUTU 读写失败: {error}")
            event.reply("操作失败，请联系管理员检查文件权限或磁盘空间。")
        return
    match = GET_HASH.match(message)
    if match:
        event.reply(key_hash(match[1].strip()))
        return
    unit = store.match(message, GROUP if group else PRIVATE)
    if unit:
        event.reply(random.choice(unit["reply"]))
        event.set_block(True)


def _dispatch(event, store, conf, user, group, cmd):
    action = cmd["action"]
    if action == "help":
        event.reply(render(conf, "HELP"))
    elif action == "list":
        _list(event, store, conf, group, cmd.get("page"))
    elif action == "add":
        _submit(event, store, conf, user, cmd)
    elif user not in conf["ADMINISTRATORS"]:
        event.reply(render(conf, "PERMISSION_DENIED"))
    elif action in ("show", "del"):
        identifier = cmd["key_hash"]
        unit = store.delete(identifier) if action == "del" else store.get(identifier)
        template = "DATA_DELETED" if action == "del" else "DATA_SHOW"
        event.reply(
            render(conf, template if unit else "DATA_NOT_FOUND", **dict(unit or {}, key_hash=identifier))
        )
    elif action == "pending":
        items = store.pending()
        if not items:
            event.reply("暂无待审投稿。")
        else:
            event.reply(_page_text([f"{uid}  {key}" for uid, key in items], cmd.get("page", 1)))
    elif action == "preview":
        unit = store.preview(cmd["uuid"])
        template = "NEW_SUBMISSION_RECEIVED" if unit else "SUBMISSION_NOT_FOUND"
        event.reply(render(conf, template, **dict(unit or {}, sbm_uuid=cmd["uuid"])))
    elif action in ("pass", "reject"):
        identifier = cmd["uuid"]
        unit = store.review(identifier, action == "pass")
        if unit is None:
            event.reply(render(conf, "SUBMISSION_NOT_FOUND", sbm_uuid=identifier))
            return
        template = "SUBMISSION_PASSED" if action == "pass" else "SUBMISSION_REJECTED"
        message = render(conf, template, **dict(unit, sbm_uuid=identifier))
        if group or user != unit["author"]:
            _notify(event, store, "private", unit["author"], message)
        event.reply(message)


def _submit(event, store, conf, user, cmd):
    auto = user in conf["WHITE_USERS"]
    if not auto and not conf["ADMINISTRATORS"]:
        event.reply(render(conf, "NOT_CONFIGURED"))
        return
    with images.prepare(cmd["keyword"], cmd["reply"]) as replies:
        identifier, unit = store.submit(user, cmd["keyword"], replies, cmd["match_type"], auto)
    if auto:
        event.reply(render(conf, "SUBMISSION_PASSED", sbm_uuid=identifier, **unit))
        return
    alert = render(conf, "NEW_SUBMISSION_RECEIVED", sbm_uuid=identifier, **unit)
    for channel in ("group", "private"):
        for target in conf["NEW_SUBMISSION_RECEIVE_" + channel.upper()]:
            _notify(event, store, channel, target, alert)
    event.reply(render(conf, "SUBMISSION_DELIVERED", sbm_uuid=identifier, **unit))


def _notify(event, store, channel, target, message):
    try:
        event.send(send_type=channel, target_id=target, message=message)
    except Exception as error:
        # 某个适配器或收件人失败不能撤销已完成的审核，也不能阻止其余通知。
        store.log(3, f"OlivaUTU {channel} 通知失败: {type(error).__name__}")


def _page_text(rows, page):
    total = (len(rows) + 9) // 10
    if page > total:
        return f"页码超出范围，共 {total} 页。"
    start = (page - 1) * 10
    heading = f"第[{page}/{total}]页\n" if total > 1 else ""
    return heading + "\n".join(f"<{i}> {v}" for i, v in enumerate(rows[start : start + 10], start + 1))


def _list(event, store, conf, group, page):
    rows = store.keywords()
    if not rows:
        event.reply(render(conf, "EMPTY_LIST"))
        return
    if page or len(rows) <= 10:
        event.reply(_page_text(rows, page or 1))
        return
    # OlivOS 对不支持的协议也暴露同名方法，且成功调用时返回 None。
    if len(rows) <= 500 and _supports_forward(event):
        channel = "group" if group else "private"
        send = getattr(event, f"send_{channel}_forward_msg", None)
        if send:
            nodes = [
                {
                    "type": "node",
                    "data": {
                        "user_id": str(event.bot_info.id),
                        "nickname": conf["NICKNAME"],
                        "content": _page_text(rows, n),
                    },
                }
                for n in range(1, (len(rows) + 9) // 10 + 1)
            ]
            try:
                if send(event.data.group_id if group else event.data.user_id, nodes) is not False:
                    return
            except Exception as error:
                store.log(3, f"OlivaUTU 合并转发失败: {type(error).__name__}")
    event.reply(_page_text(rows, 1) + "\n使用 /submit list 2 查看下一页。")


def _supports_forward(event):
    platform = getattr(event, "platform", {})
    if platform.get("sdk") != "onebot":
        return False
    import OlivOS

    adapters = ("flaskServerAPI", "onebotV11LinkServerAPI", "onebotV11HostServerAPI")
    return any(
        platform.get("model") in getattr(getattr(OlivOS, name, None), "gCheckList", ())
        for name in adapters
    )
