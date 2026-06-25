"""
Main entry point. Scrapes tweets, saves them to Parquet, then runs the analysis.

    python main.py scrape      # just collect tweets into data/tweets.parquet
    python main.py analyze     # just build the signals and plots in outputs/
    python main.py all         # both (default)
"""

import os
import sys
import json
import logging

import pandas as pd

import config
import scraper
import analysis

log = logging.getLogger("main")


def collect():
    rows = scraper.scrape(
        config.HASHTAGS, config.TARGET_TWEETS, max_workers=config.MAX_WORKERS,
        headless=config.HEADLESS, min_delay=config.MIN_DELAY,
        max_delay=config.MAX_DELAY, max_scrolls=config.MAX_SCROLLS,
    )
    df = pd.DataFrame(rows)

    # duplicate ids are already gone from the scraping step. here we also drop
    # tweets with identical text, which catches reposts and copy paste spam.
    before = len(df)
    df["_norm"] = df["content"].str.lower().str.strip()
    df = df.drop_duplicates(subset="_norm").drop(columns="_norm")
    log.info("Collected %d tweets, %d after de-duplication", before, len(df))

    os.makedirs("data", exist_ok=True)
    df.to_parquet(config.DATA_FILE, index=False)
    log.info("Saved to %s", config.DATA_FILE)
    return df


def analyze():
    if not os.path.exists(config.DATA_FILE):
        log.error("No data found. Run `python main.py scrape` first.")
        return
    # read the file in batches so we don't blow up memory on a big dataset
    df = analysis.load_features(config.DATA_FILE)
    os.makedirs(config.OUTPUT_DIR, exist_ok=True)

    signal = analysis.market_signal(df)
    tags = analysis.hashtag_signals(df)
    terms = analysis.top_tfidf_terms(analysis.iter_clean_text(config.DATA_FILE))

    analysis.plot_sentiment_over_time(df, f"{config.OUTPUT_DIR}/sentiment_over_time.png")
    analysis.plot_hashtag_signals(tags, f"{config.OUTPUT_DIR}/hashtag_signals.png")
    analysis.plot_engagement_scatter(df, f"{config.OUTPUT_DIR}/engagement_scatter.png")

    report = {
        "n_tweets": int(len(df)),
        "market_signal": signal,
        "hashtag_sentiment": tags["sentiment"].round(3).to_dict(),
        "top_terms": terms,
    }
    with open(f"{config.OUTPUT_DIR}/report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print("\nMarket signal:")
    print(f"  {signal['direction'].upper()}  {signal['signal']:+.3f} "
          f"(95% CI [{signal['ci_low']:+.3f}, {signal['ci_high']:+.3f}], n={signal['n']})")
    print(f"  outputs written to {config.OUTPUT_DIR}/")
    return report


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd == "scrape":
        collect()
    elif cmd == "analyze":
        analyze()
    elif cmd == "all":
        collect()
        analyze()
    else:
        print(__doc__)
