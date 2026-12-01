# 智庫管家 AI (SmartInventoryAI)

跨裝置智慧居家與冰箱庫存管理網頁應用（FastAPI + SQLite + PWA 手機介面）。
**支援多人獨立帳號隔離、手機直開相機拍台灣發票明細，且測試者免填任何 API Key！**

## 核心功能

1. **多人獨立空間＋免金鑰後台 AI**
   - 每位測試者可註冊自己的帳號密碼，庫存、效期與購買習慣紀錄完全獨立隔離。
   - **開發者統一後台配置**：
     - 雲端部署時，只需於後台環境變數設定 `GEMINI_API_KEY`（或 `OPENAI_API_KEY`），即自動使用雲端 AI 服務，**完全不佔用開發者本機 GPU**，測試者端亦完全看不到任何金鑰設定。
     - 本機執行時，若未設雲端金鑰則自動調用背景運行的 Ollama (`qwen2.5vl:3b`) 或內建台灣品項規則引擎。
2. **手機拍發票明細 & PWA 體驗**
   - 支援手機一鍵開啟後鏡頭（**📷 拍發票明細** / **📸 拍商品照片**），前端自動壓縮圖片加快上傳與辨識。
   - 針對台灣電子發票／感熱紙明細自動過濾載具、折價、稅額與購物袋，還原品名並自動分類。
   - 支援 iOS Safari / Android Chrome「加入主畫面」像 App 一樣全螢幕使用，並提供手機底部快捷導覽列。
3. **AI 效期警示與購買頻率建議（四種建議）**
   - 自動區分「已過期」「緊急」「注意」「安全」，並結合初始資料與使用後頻率動態輸出：`暫時不需購買`、`建議少量購買`、`建議購買`、`請使用者確認`。

---

## 快速給大家手機測試（推薦：雲端免費部署）

本專案已內建 [Dockerfile](Dockerfile) 與 [render.yaml](render.yaml)，可一鍵部署到 **Render / Zeabur / Railway / Google Cloud Run**：
1. 將專案推上 GitHub，於 Render 或 Zeabur 選擇使用 Docker 部署。
2. 於雲端後台環境變數填入開發者自己的 `GEMINI_API_KEY`（選填 `GEMINI_MODEL=gemini-2.5-flash`），並設定 `COOKIE_SECURE=true`、`SMART_INVENTORY_DB=/app/data/inventory.db`。
3. 取得公開 `https://` 網址後直接分享給測試者，對方用手機打開網址註冊帳號即可拍發票測試！

---

## 本機／同 Wi-Fi 手機測試

1. 雙擊 `start.bat`（會自動開放區網連線 `--host 0.0.0.0 --port 8000` 並顯示手機區網網址 `http://<區網IP>:8000`）。
2. 若想連本機測試也改走雲端不吃顯卡，可複製 `.env.example` 為 `.env` 並填入 `GEMINI_API_KEY`（本機測試記得維持 `COOKIE_SECURE=false`）。

## 執行自動化測試

```powershell
.\.venv\Scripts\pytest.exe tests\test_core.py -v
```
