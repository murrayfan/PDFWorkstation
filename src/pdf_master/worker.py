"""通用背景任務：依工具註冊表執行，逐檔隔離錯誤，回報整體進度，支援取消。"""
import os
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QThread, Signal

from .errors import friendly_error
from .jobs import Job, replace_file, unique_path
from .registry import Tool


class _Cancelled(Exception):
    pass


class ToolWorker(QThread):
    progress = Signal(dict)   # {"percent": int} 或 {"message": str}
    done = Signal(dict)       # {"outputs": [...], "failures": [(path, msg)], "cancelled": bool}

    def __init__(self, tool: Tool, files: List[str], options: Dict[str, Any],
                 target: Optional[str] = None, out_dir: Optional[str] = None):
        super().__init__()
        self.tool = tool
        self.files = list(files)
        self.options = dict(options)
        self.target = target
        self.out_dir = out_dir
        self._cancel = False

    def cancel(self):
        """要求取消：目前檔案處理到下一個進度點時停止 (Office 轉檔需等該檔完成)"""
        self._cancel = True

    def _make_cb(self, index: int, units: int):
        def cb(info: Dict[str, Any]):
            if self._cancel:
                raise _Cancelled()
            msg = info.get("message")
            if msg:
                self.progress.emit({"message": msg})
            cur, tot = info.get("current"), info.get("total")
            if cur is not None and tot:
                frac = min(max(cur / tot, 0.0), 1.0)
                self.progress.emit({"percent": int((index + frac) / units * 100)})
        return cb

    def run(self):
        outputs: List[str] = []
        failures: List[tuple] = []
        cancelled = False

        if self.tool.combine:
            # 先寫入暫存檔，成功後才取代目標：中途失敗或取消時，目標位置原有的檔案保持不變
            tmp = unique_path(f"{self.target}.part") if self.target else None
            job = Job(self.options, target=tmp, progress=self._make_cb(0, 1))
            try:
                result = self.tool.run(job, self.files)
                if tmp and result == tmp:
                    replace_file(tmp, self.target)
                    result = self.target
                outputs.append(result)
            except _Cancelled:
                cancelled = True
            except Exception as e:
                failures.append((self.target or "", friendly_error(e, self.target or "")))
            finally:
                if tmp and os.path.exists(tmp):
                    os.remove(tmp)
        else:
            n = len(self.files)
            for i, src in enumerate(self.files):
                if self._cancel:
                    cancelled = True
                    break
                self.progress.emit({"message": f"[{i + 1}/{n}] {os.path.basename(src)}",
                                    "percent": int(i / n * 100)})
                job = Job(self.options, out_dir=self.out_dir, progress=self._make_cb(i, n))
                try:
                    result = self.tool.run(job, src)
                    outputs.extend(result if isinstance(result, list) else [result])
                except _Cancelled:
                    job.cleanup()               # 刪除做到一半的輸出檔
                    cancelled = True
                    break
                except Exception as e:
                    job.cleanup()
                    failures.append((src, friendly_error(e, src)))

        self.done.emit({"outputs": outputs, "failures": failures, "cancelled": cancelled})
