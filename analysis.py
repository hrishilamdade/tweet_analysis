
import re
import unicodedata
import logging

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import matplotlib
matplotlib.use("Agg")  
import matplotlib.pyplot as plt
from sklearn.feature_extraction.text import TfidfVectorizer

log = logging.getLogger(__name__)

BULLISH = {"buy", "long", "bullish", "breakout", "rally", "uptrend", "accumulate",
           "moon", "rocket", "surge", "profit", "target", "strong", "bounce",
           "gain"}
BEARISH = {"sell", "short", "bearish", "breakdown", "crash", "downtrend", "dump",
           "fall", "loss", "weak", "correction", "selloff", "panic", "exit"}
NEGATIONS = {"no", "not", "never", "avoid"}


def clean_text(text):
    """NFKC normalise, drop zero-width junk, collapse whitespace."""
    if not isinstance(text, str):
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[​-‏‪-‮﻿]", "", text)   # invisible chars
    return re.sub(r"\s+", " ", text).strip()


def sentiment(text):
    """Return a score in [-1, 1]. Looks back a couple of words for negation."""
    tokens = re.findall(r"[#$]?\w+", text.lower())
    score = 0
    for i, tok in enumerate(tokens):
        if tok in BULLISH:
            w = 1
        elif tok in BEARISH:
            w = -1
        else:
            continue
        if any(tokens[j] in NEGATIONS for j in range(max(0, i - 2), i)):
            w = -w
        score += w
    return float(np.tanh(score / 3.0))


def add_features(df):
    """Clean text + add sentiment and engagement columns."""
    df = df.copy()
    df["content"] = df["content"].map(clean_text)
    df = df[df["content"].str.len() > 0]
    df["sentiment"] = df["content"].map(sentiment)
    df["engagement"] = df["likes"] + 2 * df["retweets"] + df["replies"]
    return df


def load_features(path, batch_size=5000):
    """Read the Parquet file in batches and return a small feature table.
    """
    cols = ["content", "likes", "retweets", "replies", "timestamp", "hashtags"]
    parts = []
    for batch in pq.ParquetFile(path).iter_batches(batch_size=batch_size, columns=cols):
        df = add_features(batch.to_pandas())
        parts.append(df[["sentiment", "engagement", "timestamp", "hashtags"]])
    return pd.concat(parts, ignore_index=True)


def iter_clean_text(path, batch_size=5000):
    """Yield cleaned tweet text one batch at a time, for TF-IDF.
    """
    for batch in pq.ParquetFile(path).iter_batches(batch_size=batch_size, columns=["content"]):
        for t in batch.to_pandas()["content"]:
            yield clean_text(t)


def top_tfidf_terms(texts, k=20):
    """Most important words/phrases across the corpus by mean TF-IDF."""
    vec = TfidfVectorizer(max_features=3000, ngram_range=(1, 2), min_df=2,
                          stop_words="english")
    matrix = vec.fit_transform(texts)
    means = np.asarray(matrix.mean(axis=0)).ravel()
    vocab = vec.get_feature_names_out()
    order = means.argsort()[::-1][:k]
    return [(vocab[i], round(float(means[i]), 4)) for i in order]


def market_signal(df, n_boot=1000):
    """Engagement-weighted average sentiment, with a bootstrap 95% CI.
    """
    s = df["sentiment"].to_numpy()
    w = np.log1p(df["engagement"].to_numpy()) + 0.1
    point = np.average(s, weights=w)

    rng = np.random.default_rng(0)
    idx = rng.integers(0, len(s), size=(n_boot, len(s)))
    boot = np.average(s[idx], weights=w[idx], axis=1)
    lo, hi = np.quantile(boot, [0.025, 0.975])

    direction = "bullish" if lo > 0 else "bearish" if hi < 0 else "neutral"
    return {"signal": round(float(point), 4), "ci_low": round(float(lo), 4),
            "ci_high": round(float(hi), 4), "direction": direction, "n": int(len(s))}


def hashtag_signals(df):
    """Average sentiment per hashtag (only ones with enough tweets)."""
    rows = df.explode("hashtags")
    rows = rows[rows["hashtags"].notna()]
    g = rows.groupby("hashtags").agg(sentiment=("sentiment", "mean"),
                                     n=("sentiment", "size"))
    g = g[g["n"] >= 10].sort_values("n", ascending=False)
    return g


def plot_sentiment_over_time(df, path):
    """Hourly average sentiment + tweet volume."""
    ts = df.set_index("timestamp").sort_index()
    hourly = ts["sentiment"].resample("30min").mean()
    volume = ts["sentiment"].resample("30min").size()

    fig, ax = plt.subplots(figsize=(11, 5))
    ax.axhline(0, color="grey", ls="--", lw=0.8)
    ax.plot(hourly.index, hourly.values, color="#1f77b4", lw=2)
    ax.fill_between(hourly.index, hourly.values, 0, alpha=0.15)
    ax.set_ylabel("avg sentiment")
    ax.set_ylim(-1, 1)
    ax2 = ax.twinx()
    ax2.bar(volume.index, volume.values, width=0.01, alpha=0.25, color="grey")
    ax2.set_ylabel("tweet volume")
    ax.set_title("Indian market sentiment over the last 24h")
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def plot_hashtag_signals(g, path):
    fig, ax = plt.subplots(figsize=(8, max(3, 0.4 * len(g))))
    colors = ["#2ca02c" if v > 0 else "#d62728" for v in g["sentiment"]]
    ax.barh(g.index, g["sentiment"], color=colors, alpha=0.8)
    ax.axvline(0, color="black", lw=0.8)
    ax.set_xlabel("average sentiment")
    ax.set_title("Sentiment by hashtag")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def plot_engagement_scatter(df, path, sample=4000):
    """Sentiment vs engagement. Sampled so big datasets stay cheap to plot."""
    d = df.sample(min(sample, len(df)), random_state=0)
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.scatter(d["sentiment"], np.log1p(d["engagement"]), s=8, alpha=0.3)
    ax.set_xlabel("sentiment")
    ax.set_ylabel("log(1 + engagement)")
    ax.set_title("Sentiment vs engagement")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)
