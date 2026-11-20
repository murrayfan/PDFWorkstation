"""把底層函式庫的例外轉成使用者看得懂的中文訊息。"""
import os


def friendly_error(exc: BaseException, path: str = "") -> str:
    name = os.path.basename(path) if path else "檔案"
    cls = type(exc).__name__
    msg = str(exc)

    # 我們自己拋出的 ValueError 已經是中文說明
    if isinstance(exc, ValueError) and any("一" <= ch <= "鿿" for ch in msg):
        return msg
    if isinstance(exc, FileNotFoundError):
        return f"找不到「{name}」，檔案可能已被移動或刪除。"
    if isinstance(exc, PermissionError):
        return f"無法寫入或讀取「{name}」：檔案可能正被其他程式 (如 Acrobat、Excel) 開啟，請關閉後再試。"
    if cls in ("FileNotDecryptedError", "WrongPasswordError"):
        return f"「{name}」有密碼保護，請先使用「解除密碼」工具。"
    if cls in ("FileDataError", "EmptyFileError", "PdfReadError", "PdfStreamError"):
        return f"「{name}」已損毀或不是有效的檔案，可先用「修復 PDF」工具嘗試修復。"
    if cls == "com_error":
        return f"Microsoft Office 無法處理「{name}」：請確認已安裝 Office，且檔案未在 Office 中開啟。"
    return f"處理「{name}」時發生錯誤：{msg or cls}"
