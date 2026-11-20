"""單次任務的執行環境：選項、輸出位置 (永不覆蓋既有檔案)、進度回報。"""
import os
from pathlib import Path
from typing import Any, Callable, Dict, Optional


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

    def opt(self, key: str, default: Any = None) -> Any:
        return self.options.get(key, default)

    def _dir_for(self, src: str) -> str:
        d = self.out_dir or os.path.dirname(os.path.abspath(src))
        os.makedirs(d, exist_ok=True)
        return d

    def output_file(self, src: str, suffix: str, ext: str) -> str:
        """例：report.pdf + '_rotated' + '.pdf' → report_rotated.pdf (已存在則 report_rotated (1).pdf)"""
        return unique_path(os.path.join(self._dir_for(src), f"{Path(src).stem}{suffix}{ext}"))

    def output_folder(self, src: str, suffix: str) -> str:
        path = unique_path(os.path.join(self._dir_for(src), f"{Path(src).stem}{suffix}"))
        os.makedirs(path)
        return path

    def progress(self, info: Dict[str, Any]) -> None:
        if self._progress:
            self._progress(info)
