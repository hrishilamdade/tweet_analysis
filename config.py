"""Settings for the scraper / analysis."""

# Hashtags to search for
HASHTAGS = ["#nifty50", "#sensex", "#intraday", "#banknifty", "#fno", "#midcapnifty", "finnifty", "niftyit"]

TARGET_TWEETS = 2000      # minimum tweets to collect
LOOKBACK_HOURS = 24       # only keep tweets from the last 24h

# Files
DATA_FILE = "data/tweets.parquet"
OUTPUT_DIR = "outputs"

# Scraping delays (to make sure we are not blocked)
MIN_DELAY = 1.5      # seconds between scroll actions (randomised)
MAX_DELAY = 4.0
HEADLESS = True
MAX_SCROLLS = 150
MAX_WORKERS = 4         # to scrape multiple hashtags in parallel
