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

BASE_URL = "https://id.quora.com/answer"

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

QUESTION_CARD_SELECTOR = (
    ".puppeteer_test_question_component_base"
)

QUESTION_TITLE_SELECTOR = (
    ".puppeteer_test_question_title"
)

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

            if (
                "partitionKey" in c
                and not isinstance(
                    c["partitionKey"],
                    str,
                )
            ):
                del c["partitionKey"]

        return cookies

    except Exception as e:

        print(
            f"[WARN] Failed to load cookies: {e}"
        )

        return []


COOKIES = load_cookies(COOKIES_FILE)

# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────


def clean_text(text: str) -> str:

    text = re.sub(r"\s+", " ", text)

    return text.strip()


def normalise(href: str) -> str:

    url = (
        href
        if href.startswith("http")
        else urljoin(BASE_URL, href)
    )

    parsed = urlparse(url)

    path = parsed.path.rstrip("/")

    return (
        f"{parsed.scheme}://"
        f"{parsed.netloc}"
        f"{path}"
    )


def make_id(url: str) -> str:

    return hashlib.md5(
        url.encode()
    ).hexdigest()[:12]


def is_question_url(url: str) -> bool:

    parsed = urlparse(url)

    if parsed.netloc not in (
        "id.quora.com",
        "www.quora.com",
        "quora.com",
    ):
        return False

    path = parsed.path.strip("/")

    if not path:
        return False

    # Reject feed page
    if path == "answer":
        return False

    # Reject answer URL
    if "/answer/" in parsed.path:
        return False

    reject_keywords = (
        "profile",
        "topic",
        "search",
        "spaces",
        "notifications",
        "following",
        "about",
        "contact",
        "business",
        "careers",
        "privacy",
        "tos",
    )

    if any(
        x in parsed.path
        for x in reject_keywords
    ):
        return False

    return True


# ─────────────────────────────────────────────────────────────────────────────
# JS
# ─────────────────────────────────────────────────────────────────────────────


def build_feed_js(
    rounds: int,
    pause_ms: int,
    max_links: int,
) -> str:

    return f"""
    async function sleep(ms) {{
        return new Promise(
            r => setTimeout(r, ms)
        );
    }}

    async function humanPause() {{

        let randomPause =
            3000 +
            Math.floor(Math.random() * 7000);

        console.log(
            "Human pause:",
            randomPause
        );

        await sleep(randomPause);
    }}

    async function runFeedCrawler() {{

        let previousCount = 0;
        let stagnantRounds = 0;

        for (let i = 0; i < {rounds}; i++) {{

            // ─────────────────────
            // HUMAN SCROLL
            // ─────────────────────

            let scrollAmount =
                Math.floor(
                    window.innerHeight *
                    (0.7 + Math.random())
                );

            window.scrollBy(
                0,
                scrollAmount
            );

            // random micro movement
            window.dispatchEvent(
                new MouseEvent(
                    "mousemove",
                    {{
                        clientX:
                            Math.random() * 500,
                        clientY:
                            Math.random() * 500
                    }}
                )
            );

            // ─────────────────────
            // HUMAN DELAY
            // ─────────────────────

            let delay =
                {pause_ms}
                + Math.floor(
                    Math.random() * 4000
                );

            console.log(
                "Delay:",
                delay
            );

            await sleep(delay);

            // ─────────────────────
            // CARD COUNT
            // ─────────────────────

            let cards =
                document.querySelectorAll(
                    "{QUESTION_CARD_SELECTOR}"
                );

            let currentCount =
                cards.length;

            console.log(
                "Question cards:",
                currentCount
            );

            // ─────────────────────
            // STAGNATION DETECTION
            // ─────────────────────

            if (
                currentCount <= previousCount
            ) {{

                stagnantRounds++;

                console.log(
                    "Stagnant:",
                    stagnantRounds
                );

            }} else {{

                stagnantRounds = 0;
            }}

            previousCount = currentCount;

            // ─────────────────────
            // HUMAN PAUSE
            // ─────────────────────

            if (
                stagnantRounds >= 2
            ) {{

                console.log(
                    "Human resting..."
                );

                await humanPause();
            }}

            // ─────────────────────
            // REFRESH PAGE
            // ─────────────────────

            if (
                stagnantRounds >= 4
            ) {{

                console.log(
                    "Feed stagnant. Taking long rest..."
                );

                await sleep(
                    10000 +
                    Math.floor(Math.random() * 5000)
                );

                stagnantRounds = 0;
            }}

            // ─────────────────────
            // STOP CONDITION
            // ─────────────────────

            if (
                currentCount >=
                {max_links} * 4
            ) {{

                console.log(
                    "Reached target."
                );

                break;
            }}
        }}
    }}

    await runFeedCrawler();
    """


# ─────────────────────────────────────────────────────────────────────────────
# CRAWL
# ─────────────────────────────────────────────────────────────────────────────


async def _run_crawl(
    scroll_rounds: int,
    scroll_pause: float,
    max_links: int,
) -> str:

    browser_cfg = BrowserConfig(
        headless=False,
        browser_type="chromium",
        headers=HEADERS,
        user_agent_mode="random",
        verbose=True,
        cookies=COOKIES,
        proxy=(
            PROXIES.get("https")
            or PROXIES.get("http")
        )
        if USE_PROXY
        else None,
    )

    run_cfg = CrawlerRunConfig(
        cache_mode=CacheMode.BYPASS,
        js_code=build_feed_js(
            scroll_rounds,
            int(scroll_pause * 1000),
            max_links,
        ),
        wait_for=(
            f"css:{QUESTION_CARD_SELECTOR}"
        ),
        page_timeout=90_000,
        verbose=True,
    )

    async with AsyncWebCrawler(
        config=browser_cfg
    ) as crawler:

        result = await crawler.arun(
            url=BASE_URL,
            config=run_cfg,
        )

    if not result.success:

        print(
            f"[WARN] Crawl failed: "
            f"{result.error_message}"
        )

        if not result.html:

            print("[ERROR] No HTML")

            return ""

    return result.html or ""


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────


def crawl_posts(
    scroll_rounds: int = 10,
    scroll_pause: float = 3.0,
    max_links: int = 20,
    output_file: str = (
        "../DataOutput/quora_post_links.json"
    ),
):

    print(
        f"[INFO] Crawling feed: "
        f"{BASE_URL}"
    )

    print(
        f"[INFO] Cookies loaded: "
        f"{len(COOKIES)}"
    )

    existing_ids = load_existing_ids(
        output_file,
        "id",
    )

    print(
        f"[INFO] Existing IDs: "
        f"{len(existing_ids)}"
    )

    try:

        html = asyncio.run(
            _run_crawl(
                scroll_rounds,
                scroll_pause,
                max_links,
            )
        )

    except Exception as e:

        print(
            f"[ERROR] Browser failed: {e}"
        )

        return []

    if not html:

        print("[WARN] Empty HTML")

        return []

    html_lower = html.lower()
    if any(
        x in html_lower
        for x in [
            "captcha",
            "verify you are human",
            "robot",
            "blocked",
            "login required",
            "harus masuk",
            "masuk ke quora",
            "masuk untuk membaca",
        ]
    ):
        print("[WARN] Soft login wall, captcha, or blocked content detected!")

    print(f"\n[INFO] HTML length: {len(html)}")

    # ─────────────────────────────────────────────────────────────────────────
    # PARSE
    # ─────────────────────────────────────────────────────────────────────────

    soup = BeautifulSoup(
        html,
        "html.parser",
    )

    question_cards = soup.select(
        QUESTION_CARD_SELECTOR
    )

    print(
        f"\n[INFO] Question cards found: "
        f"{len(question_cards)}"
    )

    seen_urls = set()

    results = []
    valid_urls_count = 0

    for idx, card in enumerate(question_cards):

        try:

            # ─────────────────────────────
            # TITLE
            # ─────────────────────────────

            title_el = card.select_one(
                QUESTION_TITLE_SELECTOR
            )

            question_title = ""

            if title_el:

                question_title = clean_text(
                    title_el.get_text(
                        " ",
                        strip=True,
                    )
                )

            if not question_title:
                continue

            # ─────────────────────────────
            # URL
            # ─────────────────────────────

            question_url = ""

            all_links = card.select(
                "a.puppeteer_test_link[href]"
            )

            for a in all_links:

                href = a.get("href", "")

                url = normalise(href)

                if is_question_url(url):

                    question_url = url
                    break

            if not question_url:
                continue

            # ─────────────────────────────
            # ANSWER COUNT
            # ─────────────────────────────

            answer_count = 0

            card_text = clean_text(
                card.get_text(
                    " ",
                    strip=True,
                )
            )

            match = re.search(
                r"(\d+)\s+jawaban",
                card_text,
                re.IGNORECASE,
            )

            if match:

                answer_count = int(
                    match.group(1)
                )

            # ─────────────────────────────
            # SKIP NO ANSWERS
            # ─────────────────────────────

            if answer_count <= 0:

                print(
                    f"[SKIP] No answers | "
                    f"{question_title}"
                )

                continue

            # ─────────────────────────────
            # DEDUP
            # ─────────────────────────────

            if question_url in seen_urls:
                continue

            seen_urls.add(question_url)

            link_id = make_id(
                question_url
            )

            if link_id in existing_ids:
                continue

            valid_urls_count += 1

            # ─────────────────────────────
            # SAVE
            # ─────────────────────────────

            item = {
                "id": link_id,
                "question_title": (
                    question_title
                ),
                "question_url": (
                    question_url
                ),
                "answer_count": (
                    answer_count
                ),
                "source": (
                    "id.quora.com/answer"
                ),
                "crawled_at": (
                    datetime.now(
                        timezone.utc
                    ).isoformat()
                ),
            }

            results.append(item)

            print(
                f"[FOUND] "
                f"{answer_count} answers | "
                f"{question_title}"
            )

            if (
                max_links
                and len(results)
                >= max_links
            ):
                break

        except Exception as e:

            print(
                f"[WARN] Parse failed "
                f"card {idx}: {e}"
            )

    print(
        f"\n[INFO] Valid URLs extracted: "
        f"{valid_urls_count}"
    )

    # ─────────────────────────────────────────────────────────────────────────
    # SAVE JSON
    # ─────────────────────────────────────────────────────────────────────────

    os.makedirs(
        os.path.dirname(output_file)
        or ".",
        exist_ok=True,
    )

    append_json(
        output_file,
        results,
    )

    print(
        f"\n[INFO] Saved: "
        f"{len(results)}"
    )

    print(
        f"[INFO] Output: "
        f"{output_file}"
    )

    return results


# ─────────────────────────────────────────────────────────────────────────────
# ENTRY
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Quora Feed Crawler"
    )

    parser.add_argument(
        "--scroll-rounds",
        type=int,
        default=10,
    )

    parser.add_argument(
        "--scroll-pause",
        type=float,
        default=3.0,
    )

    parser.add_argument(
        "--max-links",
        type=int,
        default=20,
    )

    parser.add_argument(
        "--output-file",
        default=(
            "../DataOutput/"
            "quora_post_links.json"
        ),
    )

    args = parser.parse_args()

    crawl_posts(
        scroll_rounds=args.scroll_rounds,
        scroll_pause=args.scroll_pause,
        max_links=args.max_links,
        output_file=args.output_file,
    )