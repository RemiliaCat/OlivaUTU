"""只下载受信 QQ 图床的图片，消息中的 file 参数不参与生成磁盘路径。"""

import re
import uuid
from contextlib import contextmanager
from http.client import HTTPException
from io import BytesIO
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

from . import config

HOSTS = {"gchat.qpic.cn", "c2cpicdw.qpic.cn", "multimedia.nt.qq.com.cn", "gchatpic.qpic.cn"}
LIMIT = 5 * 1024 * 1024
IMAGE = re.compile(r"\[(?:OP|CQ):image,([^\[\]]+)\]")
LOCAL = re.compile(r"\[OP:image,file=OlivaUTU[/\\]([a-zA-Z0-9_.-]+)\]")
FACE = re.compile(r"\[OP:face,id=[0-9]+\]")


class ImageError(ValueError):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def download(url):
    try:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc.lower() not in HOSTS:
            raise ImageError("仅支持 QQ 图床的 HTTPS 图片，请重新发送原图。")
        with build_opener(_NoRedirect).open(url, timeout=6) as response:
            content = response.read(LIMIT + 1)
        if len(content) > LIMIT:
            raise ImageError("单张图片不能超过 5 MiB。")
        from PIL import Image

        try:
            image = Image.open(BytesIO(content), formats=["JPEG", "PNG", "GIF", "WEBP"])
        except Image.DecompressionBombError as exc:
            raise ImageError("图片像素过多。") from exc
        with image:
            if image.width * image.height > 25000000:
                raise ImageError("图片像素过多。")
            extension = image.format.lower()
            image.verify()
        return content, extension
    except ImageError:
        raise
    except (OSError, HTTPException, ValueError, SyntaxError, ImportError, RuntimeError) as exc:
        raise ImageError("图片下载或校验失败，请重新发送原图。") from exc


@contextmanager
def prepare(keyword, replies):
    """只有入库成功才保留新图片。失败时不影响已有词条的文件。"""
    paths = []

    def replace(match):
        if len(paths) >= 4:
            raise ImageError("每次投稿最多 4 张图片。")
        fields = dict(field.split("=", 1) for field in match[1].split(",") if "=" in field)
        content, extension = download(fields.get("url") or fields.get("file", ""))
        name = f"{uuid.uuid4().hex}.{extension}"
        dest = config.IMAGE_PATH / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as stream:
            paths.append(dest)
            stream.write(content)
        return f"[OP:image,file=OlivaUTU/{name}]"

    try:
        for text in [keyword, *(IMAGE.sub("", reply) for reply in replies)]:
            plain = FACE.sub("", text)
            if "[OP:" in plain or "[CQ:" in plain:
                raise ImageError("投稿只支持文字、普通表情和回复中的 QQ 图片。")
        yield [IMAGE.sub(replace, reply) for reply in replies]
    except Exception:
        for path in paths:
            path.unlink(missing_ok=True)
        raise


def _names(unit):
    return {name for reply in unit["reply"] for name in LOCAL.findall(reply)}


def cleanup(removed, remaining):
    names = _names(removed)
    if not names:
        return
    for unit in remaining:
        names.difference_update(_names(unit))
    for name in names:
        if name not in (".", "..") and not name.startswith("."):
            (config.IMAGE_PATH / name).unlink(missing_ok=True)
