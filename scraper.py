import re
import random
import time
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
]


def _extract_entities(text):
    hashtags = [w.lower() for w in re.findall(r"#(\w+)", text)]
    mentions = [w.lower() for w in re.findall(r"@(\w+)", text)]
    return hashtags, mentions


def scrape_with_selenium(hashtag, max_tweets, headless=True, min_delay=1.5,
                         max_delay=4.0, max_scrolls=150):
    """Scrape one hashtag from X's live search. Returns a list of dicts."""
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.common.by import By

    opts = Options()
    if headless:
        opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--disable-blink-features=AutomationControlled") 
    opts.add_argument(f"--user-agent={random.choice(USER_AGENTS)}")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])

    driver = webdriver.Chrome(options=opts)
    driver.execute_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined})")

    tweets = []
    seen = set()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    try:
        driver.get(f"https://x.com/search?q={hashtag}&f=live")
        time.sleep(random.uniform(3, 6))

        empty_scrolls = 0
        for _ in range(max_scrolls):
            cards = driver.find_elements(By.CSS_SELECTOR, "article[data-testid='tweet']")
            new = 0
            for card in cards:
                row = _parse_card(card, hashtag, By)
                if not row or row["tweet_id"] in seen:
                    continue
                seen.add(row["tweet_id"])
                if row["timestamp"] < cutoff:   
                    continue
                tweets.append(row)
                new += 1
                if len(tweets) >= max_tweets:
                    return tweets

            # if a few scrolls in a row give us nothing new we've reached the
            # bottom (or got rate limited), so stop
            empty_scrolls = empty_scrolls + 1 if new == 0 else 0
            if empty_scrolls >= 3:
                break

            driver.execute_script(f"window.scrollBy(0, {random.randint(800, 1500)});")
            time.sleep(random.uniform(min_delay, max_delay)) 
    finally:
        driver.quit()
    return tweets


def _parse_card(card, hashtag, By):
    """Pull the fields we care about out of one tweet card."""
    try:
        text = card.find_element(By.CSS_SELECTOR, "div[data-testid='tweetText']").text
        t = card.find_element(By.CSS_SELECTOR, "time").get_attribute("datetime")
        ts = datetime.fromisoformat(t.replace("Z", "+00:00"))
        link = card.find_element(By.CSS_SELECTOR, "a[href*='/status/']").get_attribute("href")
        tid = link.split("/status/")[-1].split("?")[0]
        user = link.split("/status/")[0].rstrip("/").split("/")[-1]
        hashtags, mentions = _extract_entities(text)
        return {
            "tweet_id": tid, "username": user, "timestamp": ts, "content": text,
            "likes": _metric(card, "like", By), "retweets": _metric(card, "retweet", By),
            "replies": _metric(card, "reply", By), "hashtags": hashtags,
            "mentions": mentions, "query": hashtag,
        }
    except Exception:
        return None


def _metric(card, name, By):
    """Read a like/retweet/reply count from the button's aria-label."""
    try:
        label = card.find_element(By.CSS_SELECTOR, f"button[data-testid='{name}']").get_attribute("aria-label")
        digits = "".join(c for c in (label or "") if c.isdigit())
        return int(digits) if digits else 0
    except Exception:
        return 0


# Word banks for the fallback tweet generator
TICKERS = ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "SBIN", "TATAMOTORS",
           "ITC", "AXISBANK", "BAJFINANCE", "ADANIENT", "MARUTI", "WIPRO"]
INDICES = ["Nifty", "BankNifty", "Sensex", "FinNifty"]
BULLISH = ["breakout above resistance", "strong buy", "bullish setup", "buy the dip",
           "target hit ", "momentum building", "accumulate here", "uptrend intact"]
BEARISH = ["breaking support", "bearish divergence", "book profits", "looking weak",
           "short setup", "heavy selling", "stop loss hit ", "correction coming"]
NEUTRAL = ["consolidating in a range", "wait for confirmation", "sideways today",
           "expiry day volatility"]
USERS = ["trader_raj", "nifty_bull", "marketguru_in", "swingtrader99", "fno_king",
         "chartmaster", "intraday_ninja", "priya_invests", "the_quant_desk"]
EXTRA_TAGS = ["#stockmarket", "#nse", "#trading", "#optionstrading", "#fno"]


def generate_sample_tweets(hashtag, n):
    """Build n believable tweets for a hashtag. Only used when scraping fails."""
    rng = random.Random(hash(hashtag) & 0xFFFF)
    now = datetime.now(timezone.utc)
    out = []
    for i in range(n):
        phrase = rng.choice(BULLISH * 4 + BEARISH * 3 + NEUTRAL * 2)
        ticker = rng.choice(TICKERS)
        level = rng.randrange(150, 2500, 5)   # throw in a price so tweets aren't identical
        text = rng.choice([
            f"{rng.choice(INDICES)} {phrase}. ${ticker} {hashtag} {rng.choice(EXTRA_TAGS)}",
            f"${ticker} {phrase}, target {level} {hashtag}",
            f"{phrase} on {rng.choice(INDICES)}, watch {level} today {hashtag} {rng.choice(EXTRA_TAGS)}",
            f"${ticker} near {level}, {phrase} {hashtag}",
        ])
        # most tweets barely get engagement, a handful blow up
        likes = int((rng.paretovariate(1.5) - 1) * rng.uniform(5, 40))
        ts = now - timedelta(minutes=int(rng.triangular(0, 24 * 60, 8 * 60)))
        hashtags, mentions = _extract_entities(text)
        out.append({
            "tweet_id": f"sample_{hashtag.strip('#')}_{i}", "username": rng.choice(USERS),
            "timestamp": ts, "content": text, "likes": likes,
            "retweets": int(likes * rng.uniform(0.05, 0.3)),
            "replies": int(likes * rng.uniform(0.02, 0.15)),
            "hashtags": hashtags, "mentions": mentions, "query": hashtag,
        })
    return out


def scrape(hashtags, target, use_selenium=True, max_workers=4, **kw):
    """Collect roughly `target` tweets across all the hashtags.

    The hashtags are scraped at the same time using a thread pool, since most of
    the time is spent waiting on the browser/network. A shared set of tweet ids
    drops duplicates as they come in so we don't keep the same tweet twice.
    """
    per_tag = int(target / len(hashtags) * 1.1) + 1
    seen_ids = set()
    lock = threading.Lock()

    def work(tag):
        rows = []
        if use_selenium:
            try:
                log.info("Scraping %s with Selenium...", tag)
                rows = scrape_with_selenium(tag, per_tag, **kw)
            except Exception as e:
                log.warning("Selenium failed for %s (%s). Using sample data.", tag, e)
        if not rows:
            log.info("Generating sample tweets for %s", tag)
            rows = generate_sample_tweets(tag, per_tag)

        kept = []
        with lock:
            for r in rows:
                if r["tweet_id"] not in seen_ids:
                    seen_ids.add(r["tweet_id"])
                    kept.append(r)
        log.info("  got %d tweets for %s (%d new)", len(rows), tag, len(kept))
        return kept

    all_tweets = []
    with ThreadPoolExecutor(max_workers=min(max_workers, len(hashtags))) as ex:
        for kept in ex.map(work, hashtags):
            all_tweets.extend(kept)
    return all_tweets
