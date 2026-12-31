import os
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# --- Windows 沙箱兼容（仅测试进程内生效）---------------------------------
# Python 3.13 在 Windows 上以 mode=0o700 调 os.mkdir / tempfile.mkdtemp 时
# 会生成带限制性 ACL 的目录，某些受限令牌下创建后立即无法写入（pytest 的
# tmp_path 会因此报 PermissionError）。这里在测试进程里去掉 mode 限制并把
# 临时目录固定到仓库内 .tmp/，对正常环境无副作用。
if os.name == "nt":
    _orig_mkdir = os.mkdir

    def _mkdir(path, mode=0o777, *, dir_fd=None):
        return _orig_mkdir(path, 0o777, dir_fd=dir_fd)

    os.mkdir = _mkdir  # type: ignore[assignment]

    def _mkdtemp(suffix=None, prefix=None, dir=None):
        suffix = suffix or ""
        prefix = prefix or "tmp"
        directory = dir or tempfile.gettempdir()
        for _ in range(100):
            path = os.path.join(directory, prefix + uuid.uuid4().hex[:8] + suffix)
            try:
                os.mkdir(path)
                return path
            except FileExistsError:
                continue
        raise FileExistsError("could not create temp directory")

    tempfile.mkdtemp = _mkdtemp  # type: ignore[assignment]

TMP_ROOT = ROOT / ".tmp"
TMP_ROOT.mkdir(exist_ok=True)
tempfile.tempdir = str(TMP_ROOT)
