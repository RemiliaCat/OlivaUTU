import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from OlivaUTU import config, images
from OlivaUTU.commands import parse_rev_cmd, parse_sbm_cmd, strip_leading_bot_at
from OlivaUTU.data import GROUP, PRIVATE, Index, key_hash, normalize
from OlivaUTU.jsonio import read_json, write_json
from OlivaUTU.main import Event
from OlivaUTU.store import Store
from tools.import_chance import convert


class Parsing(unittest.TestCase):
    def test_aliases_and_escapes(self):
        for prefix in ("。投稿", "/sBm", ".SUBMIT add"):
            cmd = parse_sbm_cmd(prefix + r" a\-b-foo-bar|x\|y-prefix")
            self.assertEqual(
                cmd, dict(action="add", keyword="a-b", reply=["foo-bar", "x|y"], match_type="prefix")
            )
        self.assertEqual(parse_sbm_cmd("/submit showtime-say hi")["keyword"], "showtime")
        self.assertEqual(parse_sbm_cmd("/submit addison-text")["keyword"], "addison")
        self.assertEqual(parse_sbm_cmd("/submit a-b-c-d")["reply"], ["b-c-d"])
        self.assertIsNone(parse_rev_cmd("/notice hi"))
        self.assertEqual(parse_rev_cmd(".ADOPT id")["action"], "pass")
        self.assertEqual(parse_rev_cmd("。拒绝abc")["action"], "reject")

    def test_op_cq_delimiters(self):
        for tag in ("OP", "CQ"):
            code = f"[{tag}:image,file=a-b,url=https://example/a|b-c]"
            self.assertEqual(parse_sbm_cmd("/sbm 猫-" + code + "|猫猫-contain")["reply"], [code, "猫猫"])
        self.assertEqual(strip_leading_bot_at("[OP:at,id=10,name=猫] hi", 10), "hi")
        self.assertEqual(strip_leading_bot_at("[CQ:at,qq=10] hi", "10"), "hi")
        self.assertEqual(strip_leading_bot_at("[CQ:at,qq=11] hi", 10), "[CQ:at,qq=11] hi")

    def test_chance_conversion(self):
        base = dict(matchType="perfix", matchPlace="1", priority=5, value="A*B#xhC", division="1")
        entries = {
            k: dict(base, key=k, **options)
            for k, options in (
                ("你好", {}),
                ("群", dict(division="99")),
                ("正则", dict(matchType="reg")),
                ("脚本", dict(value="【执行】")),
                ("分页", dict(value="a[分页]b")),
                ("空", dict(value="*")),
            )
        }
        doc, errors = convert({"dataVersion": 2, "data": {"unity": entries, "bot": {"other": {}}}})
        self.assertEqual(len(errors), 6)
        self.assertEqual(len(doc["data"]), 1)
        idx = Index(doc["data"])
        self.assertIsNone(idx.match("你好呀", PRIVATE))
        self.assertEqual(idx.match("你好呀", GROUP)["reply"], ["A", "B*C"])
        with self.assertRaises(ValueError):
            convert({"data": {}})

    def test_rank(self):
        def entry(word, mode, priority=0, place=3):
            return normalize(
                dict(keyword=word, match_type=mode, reply=word, priority=priority, match_place=place),
                False,
            )

        entries = {1: entry("a", "contain"), 2: entry("ab", "prefix"), 3: entry("abc", "full", place=1)}
        idx = Index(entries)
        self.assertEqual(idx.match("abc", GROUP)["keyword"], "abc")
        self.assertEqual(idx.match("abc", PRIVATE)["keyword"], "ab")
        self.assertEqual(idx.match("zab", GROUP)["keyword"], "a")
        entries[4] = entry("bc", "contain", -1)
        self.assertEqual(Index(entries).match("abc", GROUP)["keyword"], "bc")


class Plugin(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        paths = patch.multiple(
            config,
            DATA_PATH=self.root / "data",
            CONFIG_FILE=self.root / "config.json",
            IMAGE_PATH=self.root / "images",
        )
        paths.start()
        self.addCleanup(paths.stop)
        self.proc = NS(log=Mock())
        write_json(
            config.CONFIG_FILE,
            dict(ADMINISTRATORS=[1], WHITE_USERS=[2], NEW_SUBMISSION_RECEIVE_PRIVATE=[1]),
        )
        Event.init(plugin_event=None, Proc=self.proc)
        self.store = Event.store

    def msg(self, text, user=5, group=None, **extra):
        event = NS(
            data=NS(message=text, user_id=user, group_id=group),
            bot_info=NS(id=10),
            reply=Mock(),
            set_block=Mock(),
            **extra,
        )
        if not hasattr(event, "send"):
            event.send = Mock()
        callback = Event.group_message if group is not None else Event.private_message
        callback(plugin_event=event, Proc=self.proc)
        return event

    def menu(self, action, namespace="OlivaUTU"):
        Event.menu(plugin_event=NS(data=NS(namespace=namespace, event=action)), Proc=self.proc)

    def test_round_trip_and_permissions(self):
        post = self.msg("[OP:at,id=10,name=猫] 。投稿 早安-你好-contain", group=88)
        uid = self.store.pending()[0][0]
        self.assertEqual(post.send.call_args.kwargs["target_id"], "1")
        self.assertIn(uid, post.reply.call_args.args[0])
        self.msg("大家早安").reply.assert_not_called()
        for text in ("/pass " + uid, "/no " + uid, "/submit pending"):
            self.msg(text).reply.assert_called_once_with("仅管理员可执行此命令。")
        self.assertIn(uid, self.msg("/submit pending", user=1).reply.call_args.args[0])
        self.assertIn("你好", self.msg("/submit pending " + uid, user=1).reply.call_args.args[0])
        result = self.msg("/通过 " + uid, user="1")
        self.assertEqual(result.send.call_args.kwargs["target_id"], "5")
        self.assertFalse(self.store.pending())
        self.assertIn("404", self.msg("/reject " + uid, user=1).reply.call_args.args[0])
        identifier = self.msg("/getHash 早安").reply.call_args.args[0]
        self.assertEqual(identifier, key_hash("早安"))
        for action in ("show", "del"):
            self.msg(f"/sbm {action} {identifier}").reply.assert_called_once_with(
                "仅管理员可执行此命令。"
            )
        with patch("OlivaUTU.store.read_json", side_effect=AssertionError):
            hit = self.msg("大家早安", group=88)
            hit.reply.assert_called_once_with("你好")
            hit.set_block.assert_called_once_with(True)
        self.msg("/sbm del " + identifier, user=1)
        self.assertIn("404", self.msg("/sbm show " + identifier, user=1).reply.call_args.args[0])
        self.msg("早安").reply.assert_not_called()

    def test_legacy_files(self):
        legacy = dict(keyword="猫", author=[7], reply=["喵"], match_type="full")
        write_json(self.store.custom_path, {"data": {key_hash("猫"): legacy}})
        write_json(self.store.cache_path, {"data": {"existing": dict(legacy, author=8, reply="咪咪")}})
        self.menu("plugin_reload")
        self.msg("/pass existing", user=1)
        self.store.reload()
        unit = self.store.get(key_hash("猫"))
        self.assertEqual(unit["reply"], ["喵", "咪咪"])
        self.assertEqual(unit["author"], ["7", "8"])

    def test_whitelist_and_conflicting_mode(self):
        self.msg("/submit cat-meow", user=2)
        self.msg("/submit cat-meow|purr", user=2)
        self.assertFalse(self.store.pending())
        unit = self.store.get(key_hash("cat"))
        self.assertEqual(unit["reply"], ["meow", "purr"])
        self.assertEqual(unit["author"], ["2"])
        self.assertIn("其他匹配", self.msg("/submit cat-other-contain").reply.call_args.args[0])
        self.msg("a cat").set_block.assert_not_called()

    def test_reject_notification_failure(self):
        self.msg("/submit q-a", send=Mock(side_effect=RuntimeError))
        uid = self.store.pending()[0][0]
        self.msg(".no " + uid, user=1, send=Mock(side_effect=RuntimeError)).reply.assert_called_once()
        self.assertFalse(self.store.pending())
        self.assertFalse(self.store.keywords())

    def test_config_and_menu(self):
        write_json(
            config.CONFIG_FILE,
            {
                "filter": {
                    "FILTER_GROUP_TYPE": "Whitelist",
                    "FILTER_GROUP_LIST": [88],
                    "FILTER_PRIVATE_LIST": [1],
                },
                "msgCustom": {"EMPTY_LIST": "空"},
            },
        )
        self.menu("plugin_reload")
        self.msg("/sbm list", group="88").reply.assert_called_once_with("空")
        self.msg("/sbm list", group=89).reply.assert_not_called()
        self.msg("/sbm list", user="1").reply.assert_not_called()
        self.msg("/submit a-b").reply.assert_called_once_with("尚未设置审核管理员，请联系机器人维护者。")
        self.menu("plugin_off", namespace="other")
        self.msg("/sbm list").reply.assert_called_once()
        self.menu("plugin_off")
        self.msg("/sbm list").reply.assert_not_called()
        self.menu("plugin_on")
        self.msg("/sbm list").reply.assert_called_once()
        self.assertFalse(config.DEFAULT_CUSTOM_CONFIG["ADMINISTRATORS"])

    def test_bad_reload_does_not_replace_live_data(self):
        self.msg("/sbm key-value", user=2)
        self.store.custom_path.write_text("{", encoding="utf-8")
        self.menu("plugin_reload")
        self.msg("key").reply.assert_called_once_with("value")
        self.assertIn("外部修改", self.msg("/sbm x-y", user=2).reply.call_args.args[0])
        self.assertEqual(self.store.custom_path.read_bytes(), b"{")
        Event.init(None, self.proc)
        self.assertIsNone(Event.store)
        write_json(self.store.custom_path, {"data": {}})
        self.menu("plugin_reload")
        self.assertIsNotNone(Event.store)

    def test_reload_template_error(self):
        write_json(config.CONFIG_FILE, {"msgCustom": {"SUBMISSION_DELIVERED": "{broken"}})
        self.menu("plugin_reload")
        self.assertEqual(self.store.conf["ADMINISTRATORS"], ["1"])
        self.assertEqual(self.proc.log.call_args.args[0], 4)

    def test_atomic_failure_and_retry(self):
        before = self.store.cache_path.read_bytes()
        with patch("OlivaUTU.jsonio.os.replace", side_effect=OSError):
            self.msg("/sbm test-fail")
        self.assertFalse(self.store.pending())
        self.assertEqual(self.store.cache_path.read_bytes(), before)
        self.assertEqual(len(list(config.DATA_PATH.iterdir())), 2)

    def test_interrupted_approval(self):
        uid, _ = self.store.submit("x", "hello", ["hi"], "full", False)

        def write(path, data):
            if path == self.store.cache_path:
                raise OSError()
            write_json(path, data)

        with patch("OlivaUTU.store.write_json", side_effect=write):
            self.store.review(uid, True)
            self.assertIsNone(self.store.review(uid, True))
            self.assertTrue(self.store.dirty)
        self.assertIn(uid, read_json(self.store.cache_path)["data"])
        fresh = Store(self.proc.log)
        self.assertFalse(fresh.pending())
        self.assertEqual(fresh.match("hello", GROUP)["reply"], ["hi"])

    def test_concurrent_review(self):
        def submit(i):
            return self.store.submit(str(i), "并发", [str(i)], "full", False)[0]

        with ThreadPoolExecutor(max_workers=6) as pool:
            ids = list(pool.map(submit, range(16)))
            accepted = list(pool.map(lambda uid: self.store.review(uid, True), ids * 2))
        self.assertEqual(sum(item is not None for item in accepted), 16)
        self.store.reload()
        self.assertEqual(len(self.store.match("并发", PRIVATE)["reply"]), 16)
        self.assertEqual(self.store.pending(), [])

    def test_paging_and_native_forward(self):
        for i in range(11):
            self.msg(f"/sbm k{i}-a", user=2)
        self.assertIn("/submit list 2", self.msg("/sbm list").reply.call_args.args[0])
        self.assertIn("<11> k10", self.msg("/sbm list 2").reply.call_args.args[0])
        adapter = NS(flaskServerAPI=NS(gCheckList=["default"]))
        platform = {"sdk": "onebot", "model": "default"}
        with patch.dict(sys.modules, {"OlivOS": adapter}):
            forward = Mock(return_value=None)
            self.msg(
                "/sbm list", group=88, platform=platform, send_group_forward_msg=forward
            ).reply.assert_not_called()
            target, nodes = forward.call_args.args
            self.assertEqual((target, len(nodes)), (88, 2))
            self.msg(
                "/sbm list", platform=platform, send_private_forward_msg=Mock(side_effect=RuntimeError)
            ).reply.assert_called_once()

    def test_valid_and_invalid_image_content(self):
        from io import BytesIO

        try:
            from PIL import Image
        except ImportError:
            self.skipTest("需安装 Pillow")
        content = BytesIO()
        Image.new("RGB", (2, 2)).save(content, format="PNG")
        url = "https://gchat.qpic.cn/example"
        with patch.object(images, "build_opener") as opener:
            opener.return_value.open.side_effect = [BytesIO(content.getvalue()), BytesIO(b"corrupt")]
            self.assertEqual(images.download(url), (content.getvalue(), "png"))
            with self.assertRaises(images.ImageError):
                images.download(url)

    def test_image_isolation(self):
        for url in ("file:///bad", "http://gchat.qpic.cn/a", "https://gchat.qpic.cn.bad/a"):
            with self.assertRaises(images.ImageError):
                images.download(url)
        with patch.object(images, "download", return_value=(b"test", "png")):
            self.msg("/sbm k-[OP:image,file=../escape,url=https://gchat.qpic.cn/img]")
            uid = self.store.pending()[0][0]
            (saved,) = config.IMAGE_PATH.iterdir()
            self.assertFalse((self.root / "escape").exists())
            self.msg("/reject " + uid, user=1)
            self.assertFalse(saved.exists())
            with patch("OlivaUTU.store.write_json", side_effect=OSError):
                self.msg("/sbm k-[OP:image,file=any]")
            self.assertFalse(list(config.IMAGE_PATH.iterdir()))

    def test_shared_image(self):
        config.IMAGE_PATH.mkdir()
        dest = config.IMAGE_PATH / "a.png"
        dest.write_bytes(b"image")
        image = "[OP:image,file=OlivaUTU/a.png]"
        self.store.submit("1", "a", [image], "full", True)
        uid, _ = self.store.submit("1", "b", [image], "full", False)
        self.store.delete(key_hash("a"))
        self.assertTrue(dest.exists())
        self.store.review(uid, False)
        self.assertFalse(dest.exists())
