"""
啟動入口 (開發執行 / PyInstaller 打包皆由此進入)。
套件原始碼位於 src/pdf_master/；未安裝套件時自動把 src 加入搜尋路徑。
"""
import os
import sys

if not getattr(sys, "frozen", False):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from pdf_master.app import main  # noqa: E402

if __name__ == "__main__":
    main()
