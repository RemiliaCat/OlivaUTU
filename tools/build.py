"""在 dist 中构建根目录含 app.json 的 OlivOS 插件包。"""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]


def build():
    src = ROOT / "OlivaUTU"
    target = ROOT / "dist" / "OlivaUTU.opk"
    target.parent.mkdir(exist_ok=True)
    with ZipFile(target, "w", ZIP_DEFLATED) as archive:
        for path in [src / "app.json", *sorted(src.glob("*.py")), ROOT / "LICENSE"]:
            archive.write(path, path.name)
    return target


if __name__ == "__main__":
    print(build())
