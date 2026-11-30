"""單次任務的執行環境：選項、輸出位置 (永不覆蓋既有檔案)、進度回報，以及安全的檔案取代。"""
import os
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

ERROR_NOT_SAME_DEVICE = 17     # Windows：os.replace 不能跨磁碟


def unique_path(path: str) -> str:
    """若檔案 / 資料夾已存在，依 Windows 慣例加上 (1)、(2)… 避免覆蓋"""
    if not os.path.exists(path):
        return path
    p = Path(path)
    stem, suffix = (p.stem, p.suffix) if p.suffix else (p.name, "")
    n = 1
    while True:
        candidate = p.with_name(f"{stem} ({n}){suffix}")
        if not os.path.exists(candidate):
            return str(candidate)
        n += 1


def same_file(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def replace_file(src: str, dst: str) -> None:
    """把 src 移到 dst (dst 已存在則取代)。任何時刻 dst 不是原本的檔案就是完整的新檔，
    不會因為中途失敗 (磁碟滿、跨磁碟複製中斷) 而兩者皆失。"""
    try:
        os.replace(src, dst)                      # 同一磁碟：原子操作
        return
    except OSError as e:
        if getattr(e, "winerror", None) != ERROR_NOT_SAME_DEVICE:
            raise
    tmp = unique_path(dst + ".part")              # 跨磁碟：先完整複製到目的地旁，再原子取代
    try:
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    os.remove(src)


class Job:
    def __init__(
        self,
        options: Dict[str, Any],
        out_dir: Optional[str] = None,
        target: Optional[str] = None,
        progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.options = options
        self.out_dir = out_dir      # None = 輸出到各輸入檔所在資料夾
        self.target = target        # 合併類工具：使用者在存檔對話框指定的完整路徑
        self._progress = progress
        self.created: List[str] = []    # 本任務配發的輸出路徑 (皆為原本不存在的新路徑)

    def opt(self, key: str, default: Any = None) -> Any:
        return self.options.get(key, default)

    def _dir_for(self, src: str) -> str:
        d = self.out_dir or os.path.dirname(os.path.abspath(src))
        os.makedirs(d, exist_ok=True)
        return d

    def output_file(self, src: str, suffix: str, ext: str) -> str:
        """例：report.pdf + '_rotated' + '.pdf' → report_rotated.pdf (已存在則 report_rotated (1).pdf)"""
        path = unique_path(os.path.join(self._dir_for(src), f"{Path(src).stem}{suffix}{ext}"))
        self.created.append(path)
        return path

    def output_folder(self, src: str, suffix: str) -> str:
        path = unique_path(os.path.join(self._dir_for(src), f"{Path(src).stem}{suffix}"))
        os.makedirs(path)
        self.created.append(path)
        return path

    def cleanup(self) -> None:
        """任務失敗或取消時，刪除本任務產生、可能不完整的輸出 (只會是本任務新建的路徑，絕不是原檔)。"""
        for path in reversed(self.created):
            try:
                if os.path.isdir(path):
                    shutil.rmtree(path, ignore_errors=True)
                elif os.path.isfile(path):
                    os.remove(path)
            except OSError:
                pass
        self.created.clear()

    def progress(self, info: Dict[str, Any]) -> None:
        if self._progress:
            self._progress(info)
