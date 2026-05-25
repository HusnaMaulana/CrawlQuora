import sys
import json
import time
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from Crawl.postCrawl import crawl_posts
from Crawl.answerCrawl import crawl_question_answers
from Utils.json_utils import load_existing_ids

def run_full_pipeline(
    scroll_rounds: int = 10,
    scroll_pause: float = 3.0,
    max_links: int = 20,
    posts_file: str = "DataOutput/quora_post_links.json",
    answers_file: str = "DataOutput/quora_answers.json",
):
    print("=== PIPELINE STEP 1: CRAWL POST LINKS ===")
    crawl_posts(
        scroll_rounds=scroll_rounds,
        scroll_pause=scroll_pause,
        max_links=max_links,
        output_file=posts_file,
    )
    
    print("\n=== PIPELINE STEP 2: CRAWL ANSWERS ===")
    
    # Load all collected posts
    posts_path = Path(posts_file)
    if not posts_path.exists():
        print(f"[WARN] No posts file found at {posts_file}. Pipeline finished.")
        return
        
    try:
        with posts_path.open(encoding="utf-8") as f:
            posts = json.load(f)
            if not isinstance(posts, list):
                posts = posts.get("posts", [])
    except Exception as e:
        print(f"[ERROR] Failed to load posts: {e}")
        return
        
    if not posts:
        print("[INFO] No posts to process.")
        return
        
    print(f"[INFO] Found {len(posts)} total posts.")
    
    # Check which ones have already been answered
    existing_answer_ids = load_existing_ids(answers_file, "id")
    print(f"[INFO] Found {len(existing_answer_ids)} existing scraped answers.")
    
    posts_to_process = [p for p in posts if p.get("id") not in existing_answer_ids]
    print(f"[INFO] {len(posts_to_process)} posts remaining to process.")
    
    for idx, post in enumerate(posts_to_process):
        url = post.get("question_url") or post.get("url")
        if not url:
            continue
            
        print(f"\n[Processing {idx+1}/{len(posts_to_process)}] {url}")
        
        # Run answer crawler
        crawl_question_answers(url, output_file=answers_file)
        
        # Add a small delay between questions to avoid rate-limiting
        if idx < len(posts_to_process) - 1:
            print(f"[INFO] Waiting 2 seconds before next question...")
            time.sleep(2)
            
    print("\n=== PIPELINE FINISHED ===")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Full Quora Pipeline")
    parser.add_argument("--scroll-rounds", type=int, default=10)
    parser.add_argument("--scroll-pause", type=float, default=3.0)
    parser.add_argument("--max-links", type=int, default=20)
    parser.add_argument("--posts-file", default="DataOutput/quora_post_links.json")
    parser.add_argument("--answers-file", default="DataOutput/quora_answers.json")
    
    args = parser.parse_args()
    
    run_full_pipeline(
        scroll_rounds=args.scroll_rounds,
        scroll_pause=args.scroll_pause,
        max_links=args.max_links,
        posts_file=args.posts_file,
        answers_file=args.answers_file,
    )
