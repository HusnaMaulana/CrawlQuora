import asyncio
import hashlib
import json
import os
import re
import argparse
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from Utils.json_utils import append_json, load_existing_ids

from crawl4ai import (
    AsyncWebCrawler,
    BrowserConfig,
    CrawlerRunConfig,
    CacheMode,
)

# ─────────────────────────────────────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────────────────────────────────────

USE_PROXY = False

PROXIES = {
    "http": os.environ.get("HTTP_PROXY"),
    "https": os.environ.get("HTTPS_PROXY"),
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8",
}

ANSWER_SELECTOR = "div[class*='dom_annotate_question_answer_item']"

READ_MORE_SELECTOR = ".qt_read_more"

# ─────────────────────────────────────────────────────────────────────────────
# LOAD COOKIES
# ─────────────────────────────────────────────────────────────────────────────

COOKIES_FILE = Path(__file__).resolve().parent / "cookies.json"


def load_cookies(path: Path) -> list[dict]:

    if not path.exists():
        print(f"[WARN] cookies.json not found at {path}")
        return []

    try:

        with path.open(encoding="utf-8") as f:
            data = json.load(f)

        cookies = []

        if isinstance(data, list):
            cookies = data

        elif isinstance(data, dict):
            cookies = data.get("cookies", [])

        for c in cookies:

            if "sameSite" in c:

                val = str(c["sameSite"]).lower()

                if val in ("no_restriction", "none"):
                    c["sameSite"] = "None"

                elif val == "lax":
                    c["sameSite"] = "Lax"

                elif val == "strict":
                    c["sameSite"] = "Strict"

                else:
                    del c["sameSite"]

            if "partitionKey" in c and not isinstance(c["partitionKey"], str):
                del c["partitionKey"]

        return cookies

    except Exception as e:

        print(f"[WARN] Failed loading cookies: {e}")

        return []


COOKIES = load_cookies(COOKIES_FILE)

# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────


def make_id(url: str) -> str:
    return hashlib.md5(url.encode()).hexdigest()[:12]


def clean_text(text: str) -> str:

    text = re.sub(r"\s+", " ", text)

    return text.strip()


def build_expand_js(rounds: int = 10, pause_ms: int = 2000) -> str:
    """
    Gradually scroll down the page and click all read more buttons.
    """

    return f"""
    async function runAnswerCrawler() {{
        for (let i = 0; i < {rounds}; i++) {{
            window.scrollBy(0, window.innerHeight);

            let delay = {pause_ms} + Math.floor(Math.random() * 1000);
            await new Promise(r => setTimeout(r, delay));

            let buttons = document.querySelectorAll("{READ_MORE_SELECTOR}");
            for (let btn of buttons) {{
                try {{
                    btn.click();
                    await new Promise(r => setTimeout(r, 1000));
                }} catch(e) {{
                    console.log("Click failed", e);
                }}
            }}
        }}
    }}
    await runAnswerCrawler();
    """


# ─────────────────────────────────────────────────────────────────────────────
# CRAWL QUESTION PAGE
# ─────────────────────────────────────────────────────────────────────────────


async def _crawl_question_page(
    url: str,
) -> str:

    browser_cfg = BrowserConfig(
        headless=False,
        browser_type="chromium",
        headers=HEADERS,
        user_agent_mode="random",
        verbose=True,
        cookies=COOKIES,
        proxy=(PROXIES.get("https") or PROXIES.get("http")) if USE_PROXY else None,
    )

    run_cfg = CrawlerRunConfig(
        cache_mode=CacheMode.BYPASS,
        js_code=build_expand_js(),
        wait_for=f"css:.puppeteer_test_answer_content",
        page_timeout=90_000,
        verbose=True,
    )

    async with AsyncWebCrawler(config=browser_cfg) as crawler:

        result = await crawler.arun(
            url=url,
            config=run_cfg,
        )

    if not result.success:

        print(f"[WARN] Crawl failed: " f"{result.error_message}")

        if not result.html:

            print("[ERROR] Empty HTML")

            return ""

    return result.html or ""


# ─────────────────────────────────────────────────────────────────────────────
# PARSE ANSWERS
# ─────────────────────────────────────────────────────────────────────────────


def parse_answers(html: str) -> list[dict]:

    soup = BeautifulSoup(html, "html.parser")

    answer_blocks = soup.select(ANSWER_SELECTOR)

    print(f"[INFO] Answer blocks found: " f"{len(answer_blocks)}")

    results = []
    seen_ids = set()

    for idx, block in enumerate(answer_blocks):

        try:

            # ─────────────────────────────────────────────
            # ANSWER CONTENT
            # ─────────────────────────────────────────────

            content_el = block.select_one(".puppeteer_test_answer_content")

            content = ""

            if content_el:

                content = clean_text(content_el.get_text(" ", strip=True))

            # Skip empty answer
            if not content:
                continue

            # ─────────────────────────────────────────────
            # ANSWER URL
            # ─────────────────────────────────────────────

            answer_link = block.select_one("a.answer_timestamp")

            answer_url = ""

            if answer_link:

                answer_url = answer_link.get("href", "")

            # ─────────────────────────────────────────────
            # ANSWER DATE
            # ─────────────────────────────────────────────

            answer_date = ""

            if answer_link:

                answer_date = clean_text(answer_link.get_text(strip=True))

            # ─────────────────────────────────────────────
            # UPVOTE
            # ─────────────────────────────────────────────

            upvote = 0

            vote_spans = block.select(".puppeteer_test_button_text")

            for span in vote_spans:

                text = clean_text(span.get_text(" ", strip=True))

                match = re.search(r"\b(\d+)\b", text)

                if match:

                    upvote = int(match.group(1))

                    break

            # ─────────────────────────────────────────────
            # GENERATE ID & DEDUP
            # ─────────────────────────────────────────────

            unique_source = answer_url + content[:100]

            answer_id = hashlib.md5(unique_source.encode()).hexdigest()[:12]
            
            if answer_id in seen_ids:
                continue
            seen_ids.add(answer_id)

            # ─────────────────────────────────────────────
            # SAVE
            # ─────────────────────────────────────────────

            results.append(
                {
                    "id": answer_id,
                    "answer_date": answer_date,
                    "answer_body": content,
                    "like_upvote": upvote,
                    "url": answer_url,
                }
            )

        except Exception as e:

            print(f"[WARN] Failed parsing answer " f"{idx}: {e}")

    return results


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────


def crawl_question_answers(
    url: str,
    output_file: str = ("../DataOutput/quora_answers.json"),
):

    print(f"[INFO] Crawling: {url}")

    try:

        html = asyncio.run(_crawl_question_page(url))

    except Exception as e:

        print(f"[ERROR] Browser failed: {e}")

        return []

    if not html:

        print("[WARN] Empty HTML")

        return []

    print("\n[HTML PREVIEW]")
    print(html[:2000])

    soup = BeautifulSoup(html, "html.parser")
    question_title = ""
    title_el = soup.select_one(".puppeteer_test_question_title")
    if title_el:
        question_title = clean_text(title_el.get_text(" ", strip=True))
    else:
        if soup.title and soup.title.string:
            question_title = soup.title.string.replace(" - Quora", "").strip()

    answers = parse_answers(html)

    output = {
        "id": make_id(url),
        "url": url,
        "question_title": question_title,
        "answers": answers,
        "crawled_at": datetime.now(timezone.utc).isoformat(),
    }

    os.makedirs(
        os.path.dirname(output_file) or ".",
        exist_ok=True,
    )

    append_json(
        output_file,
        [output],
    )

    print(f"\n[INFO] Answers saved: " f"{len(answers)}")

    print(f"[INFO] Output: " f"{output_file}")

    return output


# ─────────────────────────────────────────────────────────────────────────────
# ENTRY
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":

    parser = argparse.ArgumentParser(description="Quora Answer Crawler")

    parser.add_argument(
        "--url",
        required=True,
        help="Question URL",
    )

    parser.add_argument(
        "--output-file",
        default=("../DataOutput/quora_answers.json"),
    )

    args = parser.parse_args()

    crawl_question_answers(
        url=args.url,
        output_file=args.output_file,
    )
