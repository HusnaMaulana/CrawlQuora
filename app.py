import argparse
import sys
from Crawl.postCrawl import crawl_posts
from Crawl.answerCrawl import crawl_question_answers
from Pipeline.pipeline import run_full_pipeline

def main():
    parser = argparse.ArgumentParser(description="Quora Crawler Pipeline Orchestrator")
    
    subparsers = parser.add_subparsers(dest="stage", help="Pipeline stage to run")
    
    # 1. Crawl Links Stage
    crawl_parser = subparsers.add_parser("crawl-links", help="Run the crawler to get post links")
    crawl_parser.add_argument("--scroll-rounds", type=int, default=10, help="Number of scroll rounds")
    crawl_parser.add_argument("--scroll-pause", type=float, default=3.0, help="Pause between scrolls in seconds")
    crawl_parser.add_argument("--max-links", type=int, default=20, help="Maximum number of links to extract")
    crawl_parser.add_argument("--output-file", default="DataOutput/quora_post_links.json", help="Output file path")
    
    # 2. Crawl Answers Stage
    answer_parser = subparsers.add_parser("crawl-answers", help="Run the crawler on a specific question URL")
    answer_parser.add_argument("--url", required=True, help="Question URL to scrape")
    answer_parser.add_argument("--output-file", default="DataOutput/quora_answers.json")

    # 3. Full Pipeline
    all_parser = subparsers.add_parser("all", help="Run the entire pipeline (links -> answers)")
    all_parser.add_argument("--scroll-rounds", type=int, default=10)
    all_parser.add_argument("--scroll-pause", type=float, default=3.0)
    all_parser.add_argument("--max-links", type=int, default=20)
    all_parser.add_argument("--posts-file", default="DataOutput/quora_post_links.json")
    all_parser.add_argument("--answers-file", default="DataOutput/quora_answers.json")
    
    args = parser.parse_args()
    
    if not args.stage:
        parser.print_help()
        sys.exit(1)
        
    print(f"--- Starting Pipeline: {args.stage} ---")
    
    if args.stage == "crawl-links":
        crawl_posts(
            scroll_rounds=args.scroll_rounds,
            scroll_pause=args.scroll_pause,
            max_links=args.max_links,
            output_file=args.output_file
        )
    elif args.stage == "crawl-answers":
        crawl_question_answers(
            url=args.url,
            output_file=args.output_file
        )
    elif args.stage == "all":
        run_full_pipeline(
            scroll_rounds=args.scroll_rounds,
            scroll_pause=args.scroll_pause,
            max_links=args.max_links,
            posts_file=args.posts_file,
            answers_file=args.answers_file
        )
        
    print("\n--- Pipeline execution finished ---")

if __name__ == "__main__":
    main()
