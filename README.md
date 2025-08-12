# Blogger → Notion 手動同步工具

把 **Blogger** 指定文章（貼網址或 postId）同步到 **Notion Database**。  
支援：文字、清單、標題、程式碼區塊與 **圖片（external link）**，按原文順序插入。

> 核心原則：**手動觸發、可控搬運**（非自動排程）。  
> 執行環境建議放在 GCP VM 上，避免把憑證散落在個人電腦。

---

## 目錄
- [功能特色](#功能特色)
- [前置需求](#前置需求)
- [一步一步設定](#一步一步設定)
  - [A. GCP VM（Compute Engine）](#a-gcp-vmcompute-engine)
  - [B. 啟用 Blogger API 並完成使用者授權](#b-啟用-blogger-api-並完成使用者授權)
  - [C. Notion Integration 與 Database](#c-notion-integration-與-database)
  - [D. 專案安裝與環境變數](#d-專案安裝與環境變數)
- [使用方式](#使用方式)
- [常見問題](#常見問題)
- [安全性建議](#安全性建議)

---

## 功能特色
- 指定 **Blogger 文章網址** 或 **數字 postId** 搬運
- 自動解析文章 HTML → 轉為 Notion blocks
- 依序插入 **段落 / 標題 / 清單 / 程式碼 / 圖片（外連）**
- 兼容 Blogger 常見圖片屬性（`data-original-src / data-src / srcset / src`），自動過濾不支援的圖片格式（如 `.svg`、`data:`）

---

## 前置需求
- Python 3.10（建議與此專案測試環境一致，避免套件相容性問題）
- GCP 專案 + 一台 Compute Engine VM（Ubuntu/Debian 皆可）
- 你的 Google 帳號擁有 Blogger 該部落格的閱讀權限
- Notion 工作區（可以建立 Integration 與 Database）

---

## 一步一步設定

### A. GCP VM（Compute Engine）
1. 建立 VM（例：`e2-micro` 即可），OS 用 **Ubuntu 22.04**。
2. 使用瀏覽器 **SSH** 連線到 VM。

### B. 啟用 Blogger API 並完成使用者授權
> 我們使用 **Application Default Credentials (ADC)**，在 VM 上完成「裝置登入」。

1. 在 GCP Console：**APIs & Services → Library**，搜尋 **Blogger API v3** → **Enable**。
2. 在 VM 安裝 gcloud（若尚未安裝）：
   ```bash
   sudo apt-get update
   sudo apt-get install -y google-cloud-cli
   ```
3. 設定 UTF-8（避免 gcloud 文字編碼報錯）：
   ```bash
   sudo apt-get install -y locales
   sudo locale-gen en_US.UTF-8
   sudo update-locale LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8
   export LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8
   ```
4. 在 VM 執行（**包含 cloud-platform 與 blogger.readonly 兩個 scopes**）：
   ```bash
   gcloud auth application-default login --no-launch-browser      --scopes=https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/blogger.readonly
   ```
   - 依指示在**你的本機瀏覽器**開啟 URL，貼上驗證碼，完成授權  
   - 成功後，VM 會產生 `~/.config/gcloud/application_default_credentials.json`

### C. Notion Integration 與 Database
1. 建立 Integration：到 `https://www.notion.so/my-integrations` → **New integration**  
   - 權限至少勾：**Read content**、**Insert content**（如有 **Update content** 一併勾選）
   - 複製 **Internal Integration Token**
2. 建立（或選用現有）**Database**（建議 **Table – Full page**）  
   - 有一個 `Name` 欄位（type = **Title**）
   - 把 Integration 加入這個 Database 的 **Share → Invite** 名單，權限選 **Can edit**
3. 取得 **Database ID**：在 Database 頁面 **Share → Copy link**，或從網址擷取 32 字元 UUID。

### D. 專案安裝與環境變數
1. 建資料夾（若尚未建立）
   ```bash
   mkdir -p ~/blogger_notion && cd ~/blogger_notion
   python3 -m venv venv && source venv/bin/activate
   ```
2. 安裝依賴
   ```bash
   pip install -U pip
   pip install -r requirements.txt
   ```
3. 建立 `.env`（可參考 `.env.example`）
   ```env
   NOTION_TOKEN=你的_Notion_Integration_Token
   NOTION_DATABASE_ID=你的_Database_ID
   BLOG_ID=你的_Blogger_blogId
   ```
4. 把 Notion Database 授權給剛才建立的 Integration（**沒授權會 403**）。

---

## 使用方式
```bash
source venv/bin/activate
python blogger_to_notion.py
# 輸入 Blogger 文章網址（可多個，空白分隔），或直接貼 postId（純數字）
```

---

## 常見問題
- **403（Notion）**：忘了在 Database 的 **Share** 裡 **Invite** 你的 Integration。  
- **404（Blogger）**：貼 postId 時，需確保是該 blogId 的文章。  
- **Invalid image url**：Blogger 有些圖片 Notion 外連不支援（如 `.svg`、`data:`）。  
- **圖片解析**：依序取 `<a href>` 原圖 → `data-original-src` → `data-src` → `srcset` → `src`。

---

## 安全性建議
- `.env`、憑證檔請加入 `.gitignore`。
- GitHub 開啟 2FA，PAT 權限最小化。
- 若公開服務，建議改成 Cloud Run / Cloud Functions。

### `.gitignore` 建議
```
venv/
__pycache__/
*.pyc
.env
token.json
credentials.json
```

---

## License
MIT
