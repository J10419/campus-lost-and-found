# 校園失物招領 · Campus Lost & Found

[![CI](https://github.com/J10419/campus-lost-and-found/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/J10419/campus-lost-and-found/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-315b77)](https://www.python.org/downloads/)

給校園服務台使用的本機失物招領工具。登記拾獲物品後，系統會產生編號。交還時依編號辦理認領，清單與分類統計會同步更新。

網頁和命令列共用同一份 SQLite 資料庫。一般操作不需要 API 金鑰。

![校園失物招領網頁。左側可登記拾獲物品，右側可依類別、地點篩選待認領清單。](docs/desk.png)

## 啟動網頁

準備 Python 3.11 以上版本。下載 [ZIP](https://github.com/J10419/campus-lost-and-found/archive/refs/heads/main.zip) 並解壓縮，在含有 `pyproject.toml` 的資料夾開啟終端機。也可以使用 Git 取得程式碼。

```sh
git clone https://github.com/J10419/campus-lost-and-found.git
cd campus-lost-and-found
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[web]"
.\.venv\Scripts\python.exe -m campus_lost_found web
```

**macOS 與 Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install ".[web]"
.venv/bin/python -m campus_lost_found web
```

在同一台電腦開啟 [http://127.0.0.1:7860](http://127.0.0.1:7860)。若連接埠已被使用，在 `web` 後加上 `--port 8090` 並改開對應網址。按 `Ctrl+C` 停止服務，重開時資料會保留。

## 服務台流程

1. **拾獲登記**　選擇物品和地點，可補充 50 字內的辨識特徵。把系統產生的編號記在保管袋上。
2. **尋找物品**　在待認領清單選擇類別與地點。若其他視窗剛更新過資料，按「重新整理」。
3. **辦理認領**　由服務人員核對身分與物品，交還後輸入編號和認領人代號。已認領物品會從清單移除，仍計入統計。

同一資料庫中，每個姓名或代號累計可認領兩件。系統只比對去除首尾空白後的文字，請使用可區分同名者的代號。

## 命令列

在原始碼目錄可直接用 Python 標準函式庫執行。下方的 `python` 代表 Python 3.11 以上的直譯器，Windows 可用 `py -3`，macOS 與 Linux 可用 `python3`。

```sh
python -m campus_lost_found --db demo.sqlite3 report 眼鏡 圖書館 -d "黑色細框，附眼鏡盒"
python -m campus_lost_found --db demo.sqlite3 search -c 眼鏡 -l 圖書館
python -m campus_lost_found --db demo.sqlite3 message "有人撿到我的眼鏡嗎？"
python -m campus_lost_found --db demo.sqlite3 claim 1 --name R17
python -m campus_lost_found --db demo.sqlite3 --json stats
```

以上指令使用獨立的 `demo.sqlite3`。新資料庫的第一件物品編號是 `1`，已有資料時請依登記結果替換。省略 `--db` 即使用預設資料庫。安裝套件後也能用 `campus-lost-found` 取代 `python -m campus_lost_found`。

- `search` 不帶條件時會列出所有待認領物品，最新登記排在最前面。
- `message` 支援「我在宿舍撿到眼鏡」、「在餐廳掉了水壺」和「認領 3 號」。認領時另加 `--name`。用文字登記會保存整句訊息。
- 在子命令前加上 `--json` 可取得 `ok`、`message` 和 `data`。成功回傳退出碼 `0`，操作失敗為 `1`，參數錯誤為 `2`。

## 資料與備份

| 系統 | 預設檔案 |
| --- | --- |
| Windows | `%LOCALAPPDATA%\campus-lost-and-found\items.sqlite3` |
| macOS | `~/Library/Application Support/campus-lost-and-found/items.sqlite3` |
| Linux | `$XDG_DATA_HOME/campus-lost-and-found/items.sqlite3`，未設定時從 `~/.local/share` 起算 |

執行 `python -m campus_lost_found --help` 可以查看實際預設路徑。備份時，先關閉使用該資料庫的所有程式，再複製檔案。沿用舊版資料前請先備份，使用 `--db` 指向原檔即可補上日期欄位。無法得知的舊日期會顯示為「—」。

網頁只監聽 `127.0.0.1`，沒有使用者登入功能，適合由受信任的服務人員在本機操作。資料庫會保存物品描述和認領代號，請限制檔案存取，避免在描述中記錄證件號碼或聯絡方式。

<details>
<summary>選用 Groq 解析中文訊息</summary>

在虛擬環境執行 `python -m pip install ".[groq]"`，於環境變數設定 `GROQ_API_KEY`。將下方的 `MODEL_ID` 換成帳號可用的模型名稱。

```sh
python -m campus_lost_found message "有看到我的鏡架嗎？" --groq-model MODEL_ID
```

只有命令列明確指定 `--groq-model` 時，才會把該句訊息和分類提示送到 Groq。請勿輸入個資。系統會再用本機規則核對登記和認領指令。

</details>

## 開發

執行 `python -m unittest discover -s tests -v` 可驗證核心功能。完整環境與打包方式請見 [開發指南](CONTRIBUTING.md)，版本異動與升級方式請見 [更新紀錄](CHANGELOG.md)。
