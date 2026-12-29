# 開發指南

使用 Python 3.11 以上版本。在專案根目錄建立並啟用虛擬環境後，安裝開發工具和選用功能。

```sh
python -m pip install -e ".[dev,web,groq]"
python -m unittest discover -s tests -v
python -m ruff check .
python -m ruff format --check .
python -m build
```

測試在暫存目錄建立獨立的 SQLite 檔案，外部模型由模擬回覆取代。沒有安裝 `web` 時，只有建構 Gradio 介面的測試會略過。產生的 wheel 和原始碼封裝位於 `dist/`。

## 程式結構

| 模組 | 用途 |
| --- | --- |
| `cli.py`、`ui.py` | 接收輸入並呈現結果 |
| `service.py` | 驗證登記、查詢與認領請求 |
| `repository.py` | 讀寫 SQLite，處理升級與交易 |
| `parser.py` | 解析中文指令，核對選用模型回覆 |
| `config.py` | 維護物品類別、地點與欄位上限 |

修改資料表時，請以包含已認領和未認領物品的舊資料庫驗證升級流程。修改認領規則時，請保留同時操作的測試，避免兩個視窗重複交還同一件物品。

若修改網頁，請用 `python -m campus_lost_found --db preview.sqlite3 web` 啟動獨立資料庫，試用登記、組合篩選、認領與重新整理。截圖和問題回報請使用虛構資料。

提交變更時請從 `main` 建立分支，透過 Pull Request 說明使用者會看到的差異、測試結果與必要的資料移轉步驟。請勿提交資料庫、環境變數檔或金鑰。
