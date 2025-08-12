# blogger_to_notion.py
# 功能：把指定的 Blogger 文章（網址或 postId）同步到 Notion Database
# 重點：
# - 用 .env 載入 NOTION_TOKEN / NOTION_DATABASE_ID / BLOG_ID
# - Blogger 文章網址用 getByPath 抓；貼純數字時視為 postId
# - 轉成 Notion blocks（段落/標題/清單/程式碼/圖片）
# - 圖片以 external image 依原文順序插入，濾掉無效/不支援格式（svg、data、blob）
# - 分批 PATCH /blocks/{block_id}/children，並把 page_id 轉 32 位（移除 '-'）

import os
import time
from urllib.parse import urlparse

from dotenv import load_dotenv
from bs4 import BeautifulSoup, NavigableString, Tag
import requests

from google.auth import default
from googleapiclient.discovery import build

# ---------- 設定/授權 ----------
load_dotenv()

NOTION_TOKEN = os.getenv("NOTION_TOKEN")
NOTION_DATABASE_ID = os.getenv("NOTION_DATABASE_ID")
BLOG_ID = os.getenv("BLOG_ID")  # 例：7086866650111816223

assert NOTION_TOKEN, "缺少 NOTION_TOKEN，請在 .env 設定"
assert NOTION_DATABASE_ID, "缺少 NOTION_DATABASE_ID，請在 .env 設定"
assert BLOG_ID, "缺少 BLOG_ID，請在 .env 設定"

SCOPES = ["https://www.googleapis.com/auth/blogger.readonly"]
creds, _ = default(scopes=SCOPES)
blogger_service = build("blogger", "v3", credentials=creds)

NOTION_VER = "2022-06-28"
NOTION_HEADERS = {
    "Authorization": f"Bearer {NOTION_TOKEN}",
    "Content-Type": "application/json",
    "Notion-Version": NOTION_VER,
}

# ---------- 小工具 ----------
def _nid(notion_id: str) -> str:
    """Notion page/block id → 去掉 '-' 的 32 字元形式（給 URL 用）"""
    return notion_id.replace("-", "")

def _text_rt(text: str):
    return [{"type": "text", "text": {"content": text}}] if text else []

ALLOWED_IMG_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp"}

def is_valid_image_url(u: str) -> bool:
    """僅允許 http/https + 常見點陣圖格式；拒絕 svg / data / blob 等。"""
    if not u:
        return False
    u = u.strip()
    if u.startswith(("data:", "blob:", "about:")):
        return False
    p = urlparse(u if not u.startswith("//") else "https:" + u)
    if p.scheme not in {"http", "https"} or not p.netloc:
        return False
    path_lower = p.path.lower()
    return any(path_lower.endswith(ext) for ext in ALLOWED_IMG_EXT)

def _clean_img_src(img: Tag) -> str | None:
    """
    從 <img> 與其外層 <a> 取得最合適的圖片網址，並套用有效性過濾。
    優先使用 <a href>（常是高畫質），否則再 fallback 到 data-* / srcset / src。
    """
    # 1) 外層 a[href]
    parent = img.parent
    if isinstance(parent, Tag) and (parent.name or "").lower() == "a":
        href = parent.get("href")
        if href:
            if href.startswith("//"):
                href = "https:" + href
            if is_valid_image_url(href):
                return href

    # 2) 依序嘗試 data-original-src / data-src / srcset / src
    candidates = []
    cand = img.get("data-original-src") or img.get("data-src")
    if cand:
        candidates.append(cand)

    srcset = img.get("srcset")
    if srcset:
        # 取第一個 URL（避免 "url 400w, url 800w" 取錯）
        first = srcset.split(",")[0].strip().split(" ")[0].strip()
        if first:
            candidates.append(first)

    if img.get("src"):
        candidates.append(img.get("src"))

    for c in candidates:
        if not c:
            continue
        c = c.strip()
        if c.startswith("//"):
            c = "https:" + c
        if is_valid_image_url(c):
            return c

    return None

# ---------- HTML → Notion blocks ----------
def html_to_notion_blocks(html: str):
    soup = BeautifulSoup(html or "", "html5lib")
    body = soup.body or soup
    blocks = []

    def add_paragraph(text: str):
        blocks.append({
            "object": "block",
            "type": "paragraph",
            "paragraph": {"rich_text": _text_rt(text)}
        })

    def add_heading(level: int, text: str):
        key = f"heading_{min(max(level, 1), 3)}"
        blocks.append({
            "object": "block",
            "type": key,
            key: {"rich_text": _text_rt(text)}
        })

    def add_bulleted(text: str):
        blocks.append({
            "object": "block",
            "type": "bulleted_list_item",
            "bulleted_list_item": {"rich_text": _text_rt(text)}
        })

    def add_numbered(text: str):
        blocks.append({
            "object": "block",
            "type": "numbered_list_item",
            "numbered_list_item": {"rich_text": _text_rt(text)}
        })

    def add_code(text: str, lang: str = "plain text"):
        blocks.append({
            "object": "block",
            "type": "code",
            "code": {"rich_text": _text_rt(text), "language": lang or "plain text"}
        })

    def add_image(url: str, caption: str = ""):
        block = {
            "object": "block",
            "type": "image",
            "image": {"type": "external", "external": {"url": url}}
        }
        if caption:
            block["image"]["caption"] = _text_rt(caption)
        blocks.append(block)

    def handle_node(node: Tag | NavigableString):
        if isinstance(node, NavigableString):
            text = str(node).strip()
            if text:
                add_paragraph(text)
            return
        if not isinstance(node, Tag):
            return

        name = (node.name or "").lower()

        if name in {"h1", "h2", "h3"}:
            add_heading(int(name[1]), node.get_text(" ", strip=True))
            return

        if name in {"p", "div", "section"}:
            # 單圖段落（無文字）
            imgs = node.find_all("img", recursive=False)
            if len(imgs) == 1 and not node.get_text(strip=True):
                src = _clean_img_src(imgs[0])
                if src:
                    cap = node.find("figcaption")
                    caption = cap.get_text(" ", strip=True) if cap else ""
                    add_image(src, caption)
                return
            # 一般段落：先文字再段內圖片
            text = node.get_text("\n", strip=True)
            if text:
                add_paragraph(text)
            for img in node.find_all("img"):
                src = _clean_img_src(img)
                if src:
                    add_image(src)
            return

        if name in {"ul", "ol"}:
            for li in node.find_all("li", recursive=False):
                t = li.get_text(" ", strip=True)
                (add_bulleted if name == "ul" else add_numbered)(t)
            return

        if name in {"pre", "code"}:
            code_tag = node
            lang = ""
            classes = code_tag.get("class") or []
            for c in classes:
                if c.startswith("language-"):
                    lang = c.replace("language-", "")
            text = code_tag.get_text("", strip=False)
            add_code(text, lang or "plain text")
            return

        if name == "img":
            src = _clean_img_src(node)
            if src:
                add_image(src)
            return

        if name == "figure":
            img = node.find("img")
            if img:
                src = _clean_img_src(img)
                cap = node.find("figcaption")
                caption = cap.get_text(" ", strip=True) if cap else ""
                if src:
                    add_image(src, caption)
            return

        # 其他：遞迴子節點
        for child in node.children:
            handle_node(child)

    # 只遍歷 body 直層
    for child in body.children:
        handle_node(child)

    # 合併連續空段落，避免 400
    cleaned = []
    prev_empty = False
    for b in blocks:
        if b["type"] == "paragraph" and not b["paragraph"]["rich_text"]:
            if prev_empty:
                continue
            prev_empty = True
        else:
            prev_empty = False
        cleaned.append(b)

    if not cleaned:
        add_paragraph("")
        return blocks
    return cleaned

# ---------- Blogger 拉文章 ----------
def fetch_post(url_or_id: str):
    if url_or_id.isdigit():
        return blogger_service.posts().get(blogId=BLOG_ID, postId=url_or_id).execute()
    parsed = urlparse(url_or_id)
    path = parsed.path
    if not path or path == "/":
        raise ValueError(f"網址沒有文章路徑：{url_or_id}")
    return blogger_service.posts().getByPath(blogId=BLOG_ID, path=path).execute()

# ---------- Notion：建立頁面 + 追加 blocks ----------
def create_page_in_notion(title: str) -> str:
    url = "https://api.notion.com/v1/pages"
    payload = {
        "parent": {"database_id": NOTION_DATABASE_ID},
        "properties": {"Name": {"title": [{"text": {"content": title[:2000]}}]}},
    }
    r = requests.post(url, headers=NOTION_HEADERS, json=payload)
    try:
        r.raise_for_status()
    except requests.HTTPError:
        print("❌ 建立頁面失敗：", r.status_code, r.text[:800])
        raise
    return r.json()["id"]  # 回傳含 '-'；URL 再用 _nid() 處理

def append_blocks(page_id: str, blocks: list):
    url = f"https://api.notion.com/v1/blocks/{_nid(page_id)}/children"
    for i in range(0, len(blocks), 80):  # 保守每批 80
        chunk = blocks[i:i + 80]
        r = requests.patch(url, headers=NOTION_HEADERS, json={"children": chunk})
        if r.status_code in (429, 503):
            time.sleep(1.2)
            r = requests.patch(url, headers=NOTION_HEADERS, json={"children": chunk})
        try:
            r.raise_for_status()
        except requests.HTTPError:
            print("❌ 追加區塊失敗：", r.status_code, r.text[:1200])
            print(f"Debug: 批次 {i//80+1}，區塊數 {len(chunk)}，URL={url}")
            raise

def sync_one(url_or_id: str):
    post = fetch_post(url_or_id)
    title = post.get("title", "Untitled")
    html = post.get("content", "") or ""
    blocks = html_to_notion_blocks(html)

    page_id = create_page_in_notion(title)
    append_blocks(page_id, blocks)
    print(f"✅ 已同步到 Notion（含圖片）：{title}")

# ---------- 入口 ----------
if __name__ == "__main__":
    raw = input("請輸入 Blogger 文章網址或 postId（可貼多個，用空白分隔）：\n").strip()
    items = [x for x in raw.split() if x.strip()]
    for item in items:
        try:
            sync_one(item)
        except Exception as e:
            print(f"❌ 失敗：{item} -> {e}")

