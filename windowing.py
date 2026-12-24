"""
windowing.py — Splits the power signal into analyzable windows.

Two strategies:
  1. slice_fixed   : fixed-duration windows with overlap (for CNN1D)
  2. slice_on_edges: windows triggered by a power jump (for DTW, RF)

A window is a dict:
    {
        "timestamps": list[str],   # ISO timestamps
        "values":     list[float], # powers in W
        "tag":        str|None,    # label if annotated
        "n_points":   int,
    }
"""

import numpy as np
import pandas as pd
from typing import Optional

# ── Helpers ────────────────────────────────────────────────────────────────────

def _rows_to_window(rows: pd.DataFrame) -> dict:
    return {
        "timestamps": rows["timestamp"].tolist(),
        "values":     rows["valeur_W"].tolist(),
        "tag":        rows["tag"].iloc[0] if "tag" in rows.columns else None,
        "n_points":   len(rows),
    }


def _majority_tag(series: pd.Series) -> Optional[str]:
    """Returns the majority tag (excluding None) in a window, or None."""
    counts = series.dropna().value_counts()
    return counts.index[0] if len(counts) > 0 else None


# ── Strategy 1: fixed windows ───────────────────────────────────────────────

def slice_fixed(
    df: pd.DataFrame,
    window_s: int = 300,   # window duration in seconds (default 5 min)
    step_s:   int = 150,   # sliding step (50% overlap)
    min_points: int = 10,  # windows that are too short are ignored
) -> list[dict]:
    """
    Splits the signal into fixed-duration windows with overlap.

    Useful for CNN1D, which requires a constant input size.
    The tag is assigned by majority vote within the window.

    Example: window_s=300, step_s=150 → one window every 2.5 min,
    each point is covered by 2 windows → better coverage.
    """
    if df.empty:
        return []

    # Convert the timestamps into seconds for the computations
    df = df.copy()
    ts = pd.to_datetime(df["timestamp"], utc=True)
    df["t_s"] = (ts - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds().astype(int)

    t_start = int(df["t_s"].iloc[0])
    t_end   = int(df["t_s"].iloc[-1])

    windows = []
    t = t_start

    while t + window_s <= t_end:
        mask = (df["t_s"] >= t) & (df["t_s"] < t + window_s)
        chunk = df[mask]

        if len(chunk) >= min_points:
            tag = _majority_tag(chunk["tag"]) if "tag" in chunk.columns else None
            windows.append({
                "timestamps": chunk["timestamp"].tolist(),
                "values":     chunk["valeur_W"].tolist(),
                "tag":        tag,
                "n_points":   len(chunk),
            })

        t += step_s

    return windows


# ── Strategy 2: windows on power edges ─────────────────────────────────

def detect_edges(
    df: pd.DataFrame,
    threshold_W: float = 100.0,  # minimum jump to trigger an edge
    min_gap_s:   int   = 30,     # ignore edges that are too close together
) -> list[int]:
    """
    Detects the indices where the power jumps by more than threshold_W.

    Independent of the tags: lets you spot events even
    on unannotated data.

    Returns a list of indices into the DataFrame.
    """
    if df.empty:
        return []

    values = df["valeur_W"].to_numpy(dtype=float)
    ts     = pd.to_datetime(df["timestamp"], utc=True)
    t_s    = (ts - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds().astype(int).to_numpy()

    edges     = []
    last_edge = -min_gap_s  # allows triggering right from the start

    for i in range(1, len(values)):
        delta = abs(values[i] - values[i - 1])
        gap   = t_s[i] - last_edge

        if delta >= threshold_W and gap >= min_gap_s:
            edges.append(i)
            last_edge = t_s[i]

    return edges


def slice_on_edges(
    df: pd.DataFrame,
    threshold_W: float = 100.0,  # edge detection threshold
    pre_s:       int   = 30,     # seconds before the edge included
    post_s:      int   = 270,    # seconds after the edge included (default 4.5 min)
    min_points:  int   = 6,      # windows that are too short are ignored
) -> list[dict]:
    """
    Creates a window around each detected power jump.

    Advantages:
    - The windows have a variable duration → suited to DTW and RandomForest
    - Centered on the event → less background noise
    - Also works on unannotated data (exploration)

    The tag is assigned by majority vote within the window.
    """
    if df.empty:
        return []

    df = df.copy()
    ts = pd.to_datetime(df["timestamp"], utc=True)
    df["t_s"] = (ts - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds().astype(int)

    edge_indices = detect_edges(df, threshold_W=threshold_W)
    windows = []

    for idx in edge_indices:
        t_edge = df["t_s"].iloc[idx]
        mask   = (df["t_s"] >= t_edge - pre_s) & (df["t_s"] <= t_edge + post_s)
        chunk  = df[mask]

        if len(chunk) < min_points:
            continue

        tag = _majority_tag(chunk["tag"]) if "tag" in chunk.columns else None
        windows.append({
            "timestamps": chunk["timestamp"].tolist(),
            "values":     chunk["valeur_W"].tolist(),
            "tag":        tag,
            "n_points":   len(chunk),
            "edge_idx":   idx,  # useful for debugging
        })

    return windows


# ── Utility: pad/truncate for CNN ──────────────────────────────────────────

def to_fixed_length(windows: list[dict], length: int) -> np.ndarray:
    """
    Converts a list of windows into a numpy array (N, length) for CNN1D.

    Windows that are too short are zero-padded on the right.
    Windows that are too long are truncated.
    """
    X = np.zeros((len(windows), length), dtype=np.float32)
    for i, w in enumerate(windows):
        vals = np.array(w["values"], dtype=np.float32)
        n    = min(len(vals), length)
        X[i, :n] = vals[:n]
    return X


# ── Quick test ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Synthetic data: flat 500W signal with a peak at 1400W
    import pandas as pd

    n = 200
    t = pd.date_range("2026-01-01", periods=n, freq="10s")
    w = [500] * n
    w[80:100] = [1400] * 20  # 200s peak

    df = pd.DataFrame({
        "timestamp": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "valeur_W":  w,
        "tag":       ["microwave"] * n,
    })

    fixed  = slice_fixed(df, window_s=120, step_s=60)
    edges  = slice_on_edges(df, threshold_W=100, pre_s=20, post_s=60)

    print(f"Fixed windows    : {len(fixed)}")
    print(f"Windows on edges : {len(edges)}")
    if edges:
        print(f"  1st window: {edges[0]['n_points']} pts, tag={edges[0]['tag']}")
