# Indian Market Tweet Scraper & Signal Analysis

Collects tweets about the Indian stock market (`#nifty50`, `#sensex`,
`#intraday`, `#banknifty`), stores them as Parquet, and turns the text into a
simple bullish/bearish trading signal.

Tweets are scraped with Selenium
(browser automation)

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Usage

```bash
python main.py scrape     # collect tweets -> data/tweets.parquet
python main.py analyze    # build signals + plots -> outputs/
python main.py all        # both (default)
```

## How it works

**Scraping (`scraper.py`)**
Uses Selenium to open X's live search for each hashtag and read the rendered
tweet cards (username, time, text, likes/retweets/replies). To avoid getting
blocked it rotates the User-Agent, hides the `navigator.webdriver` flag, scrolls
in random steps with random delays, and stops when no new tweets appear.

X now hides search behind a login and blocks bots aggressively, so a live scrape
isn't always possible. When Selenium can't run (no Chrome / no session / blocked)
the scraper falls back to a built-in sample-tweet generator so the rest of the
pipeline still works. This is clearly logged.

**Storage & cleaning (`main.py`, `analysis.py`)**
Tweets are de-duplicated (by tweet id and by exact text, to drop reposts/spam)
and saved to **Parquet** (compact, columnar). Text is unicode-normalised (NFKC)
and zero-width characters are stripped, while Hindi/Hinglish is kept as-is.

**Signals (`analysis.py`)**
- A small finance word-list scores each tweet's sentiment in `[-1, 1]`, with
  basic negation handling ("not buy" flips).
- TF-IDF pulls out the most important words/phrases.
- Tweets are combined into one market signal, weighted by engagement, with a
  **bootstrap 95% confidence interval**. If the interval crosses zero the signal
  is "neutral" (opinion is split) rather than a buy/sell.

## Performance & scalability

The pipeline is built to keep working as the data grows:

- **Concurrent scraping** - the hashtags are scraped in parallel with a thread
  pool (`ThreadPoolExecutor` in `scraper.py`). Scraping is I/O-bound (waiting on
  the network / browser), so threads give a real speed-up.
- **Efficient real-time de-duplication** - a shared `set` of tweet ids drops
  duplicates as they stream in (O(1) lookups), so the same tweet is never held
  twice. Exact-duplicate text is removed before saving.
- **Memory-efficient handling of large datasets** - analysis reads the Parquet
  file in **batches** (`iter_batches`, only the needed columns) and computes
  features per batch, dropping the bulky raw text after scoring. TF-IDF is fed a
  streaming generator of text, so the full corpus is never all in memory at once;
  plots are sampled. Peak memory is roughly one batch, not the whole file.
- **Scales to ~10x more data** - because of the above (columnar Parquet +
  batched reads + streaming dedup + sampled plots), processing 20k+ tweets uses
  about the same memory as 2k. `batch_size` in `analysis.py` is the one knob to
  trade memory vs speed.

## Outputs (`outputs/`)

- `report.json` - overall signal, per-hashtag sentiment, top TF-IDF terms
- `sentiment_over_time.png` - sentiment + tweet volume over 24h
- `hashtag_signals.png` - average sentiment per hashtag
- `engagement_scatter.png` - sentiment vs engagement (sampled to stay light)

A sample run is in `data/sample_tweets.csv` and the `outputs/`
folder.

## Files

```
config.py      settings (hashtags, target count, delays)
scraper.py     Selenium scraper + sample-data fallback
analysis.py    cleaning, sentiment, TF-IDF, signals, plots
main.py        ties it together (scrape -> store -> analyze)
```
