"""SVG terminal candlestick, moving-average, volume, and sparkline geometry helpers."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from app.features import OhlcBar, PricePoint


def build_sparkline_geometry(
    series: tuple[PricePoint, ...],
    *,
    width: int = 600,
    height: int = 160,
    pad_x: int = 14,
    pad_y: int = 18,
) -> dict[str, object] | None:
    """Compute SVG polyline/area coordinates and summary bounds for completed closes."""
    if len(series) < 2:
        return None

    closes = [pt.close for pt in series]
    min_close = min(closes)
    max_close = max(closes)
    span = max_close - min_close

    usable_w = width - 2 * pad_x
    usable_h = height - 2 * pad_y
    n = len(series)

    coords: list[tuple[float, float]] = []
    for idx, pt in enumerate(series):
        x = pad_x + (idx / (n - 1)) * usable_w
        if span <= 1e-12:
            y = pad_y + usable_h / 2.0
        else:
            norm = (pt.close - min_close) / span
            y = pad_y + (1.0 - norm) * usable_h
        coords.append((round(x, 2), round(y, 2)))

    line_points = " ".join(f"{x},{y}" for x, y in coords)
    bottom_y = round(height - pad_y, 2)
    area_points = f"{coords[0][0]},{bottom_y} {line_points} {coords[-1][0]},{bottom_y}"

    first_close = closes[0]
    last_close = closes[-1]
    window_change_pct = (
        ((last_close / first_close) - 1.0) * 100.0 if first_close > 0 else 0.0
    )
    sign = "+" if window_change_pct > 0 else ""

    return {
        "width": width,
        "height": height,
        "line_points": line_points,
        "area_points": area_points,
        "last_x": coords[-1][0],
        "last_y": coords[-1][1],
        "start_date": series[0].date,
        "end_date": series[-1].date,
        "min_close": min_close,
        "max_close": max_close,
        "min_close_formatted": f"{min_close:,.2f}",
        "max_close_formatted": f"{max_close:,.2f}",
        "bars_count": n,
        "window_change_formatted": f"{sign}{window_change_pct:.2f}%",
    }


def _format_price(val: float) -> str:
    return f"{val:,.2f}"


def _format_pct(val: float | None) -> str:
    if val is None:
        return "—"
    pct = val * 100.0
    sign = "+" if pct > 0 else ""
    return f"{sign}{pct:.2f}%"


def _format_volume(val: float | None) -> str:
    if val is None:
        return "—"
    if val >= 1_000_000_000:
        return f"{val / 1_000_000_000:.2f}B"
    if val >= 1_000_000:
        return f"{val / 1_000_000:.2f}M"
    if val >= 1_000:
        return f"{val / 1_000:.1f}K"
    return f"{int(round(val))}"


def _build_ssr_candlestick_svg(
    bars: tuple[OhlcBar, ...],
    *,
    has_volume: bool,
    width: int = 860,
    height: int = 380,
) -> dict[str, Any] | None:
    """Compute server-rendered candlestick, MA, volume, and axis geometry."""
    if len(bars) < 2:
        return None

    pad_left = 12.0
    pad_right = 76.0
    pad_top = 16.0
    pad_bottom = 28.0
    vol_height = 68.0 if has_volume else 0.0
    vol_gap = 14.0 if has_volume else 0.0

    price_top = pad_top
    price_height = height - pad_top - pad_bottom - vol_height - vol_gap
    price_bottom = price_top + price_height
    vol_top = price_bottom + vol_gap
    vol_bottom = vol_top + vol_height

    usable_w = width - pad_left - pad_right
    n = len(bars)
    step_x = usable_w / n
    body_w = max(2.0, min(12.0, step_x * 0.64))

    price_values: list[float] = []
    for bar in bars:
        price_values.extend([bar.high, bar.low])
        if bar.ma_5 is not None:
            price_values.append(bar.ma_5)
        if bar.ma_20 is not None:
            price_values.append(bar.ma_20)

    raw_min = min(price_values)
    raw_max = max(price_values)
    raw_span = raw_max - raw_min
    pad_val = raw_span * 0.06 if raw_span > 1e-12 else max(raw_max * 0.02, 1.0)
    y_min = raw_min - pad_val
    y_max = raw_max + pad_val
    y_span = y_max - y_min

    def price_to_y(p: float) -> float:
        return round(price_top + (1.0 - (p - y_min) / y_span) * price_height, 2)

    max_vol = max((b.volume or 0.0) for b in bars) if has_volume else 0.0

    candles: list[dict[str, Any]] = []
    ma5_pts: list[str] = []
    ma20_pts: list[str] = []

    for idx, bar in enumerate(bars):
        cx = round(pad_left + (idx + 0.5) * step_x, 2)
        y_open = price_to_y(bar.open)
        y_close = price_to_y(bar.close)
        y_high = price_to_y(bar.high)
        y_low = price_to_y(bar.low)
        is_up = bar.close >= bar.open
        rect_y = round(min(y_open, y_close), 2)
        rect_h = round(max(1.5, abs(y_close - y_open)), 2)

        vol_y = None
        vol_h = None
        if has_volume and bar.volume is not None and max_vol > 0:
            vh = max(1.0, (bar.volume / max_vol) * vol_height)
            vol_h = round(vh, 2)
            vol_y = round(vol_bottom - vh, 2)

        candles.append(
            {
                "index": idx,
                "date": bar.date,
                "cx": cx,
                "x": round(cx - body_w / 2.0, 2),
                "width": round(body_w, 2),
                "y_rect": rect_y,
                "h_rect": rect_h,
                "y_high": y_high,
                "y_low": y_low,
                "is_up": is_up,
                "vol_y": vol_y,
                "vol_h": vol_h,
            }
        )

        if bar.ma_5 is not None:
            ma5_pts.append(f"{cx},{price_to_y(bar.ma_5)}")
        if bar.ma_20 is not None:
            ma20_pts.append(f"{cx},{price_to_y(bar.ma_20)}")

    grid_ticks: list[dict[str, Any]] = []
    for i in range(5):
        frac = i / 4.0
        val = y_max - frac * y_span
        y_pos = round(price_top + frac * price_height, 2)
        grid_ticks.append({"y": y_pos, "label": _format_price(val)})

    x_ticks: list[dict[str, Any]] = []
    tick_indices = sorted(
        {0, max(0, (n - 1) // 4), max(0, (n - 1) // 2), max(0, (3 * (n - 1)) // 4), n - 1}
    )
    for ti in tick_indices:
        x_ticks.append(
            {
                "x": candles[ti]["cx"],
                "label": bars[ti].date[5:] if len(bars[ti].date) == 10 else bars[ti].date,
                "anchor": "start" if ti == 0 else ("end" if ti == n - 1 else "middle"),
            }
        )

    return {
        "width": width,
        "height": height,
        "plot_left": pad_left,
        "plot_right": round(width - pad_right, 2),
        "price_top": price_top,
        "price_bottom": round(price_bottom, 2),
        "vol_top": round(vol_top, 2),
        "vol_bottom": round(vol_bottom, 2),
        "has_volume": has_volume,
        "candles": candles,
        "ma5_points": " ".join(ma5_pts),
        "ma20_points": " ".join(ma20_pts),
        "grid_ticks": grid_ticks,
        "x_ticks": x_ticks,
        "last_close_y": price_to_y(bars[-1].close),
        "last_close_label": _format_price(bars[-1].close),
        "last_is_up": bars[-1].close >= bars[-1].open,
    }


def build_terminal_chart_payload(
    *,
    symbol: str,
    latest_date: str,
    recent_series: tuple[PricePoint, ...],
    ohlc_bars: tuple[OhlcBar, ...],
    ohlc_available: bool,
    skipped_ohlc_bars: int,
    has_volume: bool,
) -> dict[str, Any] | None:
    """Build full historical candlestick terminal payload with fallback close-only mode."""
    if len(recent_series) < 2 and len(ohlc_bars) < 2:
        return None

    if ohlc_available and len(ohlc_bars) >= 2:
        highs = [b.high for b in ohlc_bars]
        lows = [b.low for b in ohlc_bars]
        first_close = ohlc_bars[0].close
        last_close = ohlc_bars[-1].close
        period_high = max(highs)
        period_low = min(lows)
        up_sessions = sum(1 for b in ohlc_bars if b.close > b.open)
        down_sessions = len(ohlc_bars) - up_sessions
        change_pct = ((last_close / first_close) - 1.0) * 100.0 if first_close > 0 else 0.0
        sign = "+" if change_pct > 0 else ""

        bars_payload: list[dict[str, Any]] = []
        for b in ohlc_bars:
            item = asdict(b)
            item["open_fmt"] = _format_price(b.open)
            item["high_fmt"] = _format_price(b.high)
            item["low_fmt"] = _format_price(b.low)
            item["close_fmt"] = _format_price(b.close)
            item["change_fmt"] = _format_pct(b.change_pct)
            item["volume_fmt"] = _format_volume(b.volume)
            item["ma_5_fmt"] = _format_price(b.ma_5) if b.ma_5 is not None else "—"
            item["ma_20_fmt"] = _format_price(b.ma_20) if b.ma_20 is not None else "—"
            bars_payload.append(item)

        default_slice = ohlc_bars[-63:] if len(ohlc_bars) > 63 else ohlc_bars
        ssr_svg = _build_ssr_candlestick_svg(default_slice, has_volume=has_volume)

        status_note = (
            f"Excluded {skipped_ohlc_bars} historical row(s) with missing or invalid OHLC values."
            if skipped_ohlc_bars > 0
            else None
        )

        return {
            "mode": "candlestick",
            "source": "Yahoo Finance (yfinance)",
            "symbol": symbol,
            "adjustment": "auto_adjust=True (dividend & split adjusted)",
            "interval": "1D (completed daily bars only)",
            "latest_completed_bar": latest_date,
            "historical_notice": (
                "Historical completed daily bars only — not live intraday quotes and not a forecast."
            ),
            "has_volume": has_volume,
            "skipped_ohlc_bars": skipped_ohlc_bars,
            "ohlc_status_note": status_note,
            "bars_count": len(ohlc_bars),
            "start_date": ohlc_bars[0].date,
            "end_date": ohlc_bars[-1].date,
            "min_close": period_low,
            "max_close": period_high,
            "min_close_formatted": _format_price(period_low),
            "max_close_formatted": _format_price(period_high),
            "window_change_formatted": f"{sign}{change_pct:.2f}%",
            "summary": {
                "bars_count": len(ohlc_bars),
                "start_date": ohlc_bars[0].date,
                "end_date": ohlc_bars[-1].date,
                "period_open_formatted": _format_price(ohlc_bars[0].open),
                "period_close_formatted": _format_price(last_close),
                "period_high_formatted": _format_price(period_high),
                "period_low_formatted": _format_price(period_low),
                "window_change_formatted": f"{sign}{change_pct:.2f}%",
                "up_sessions": up_sessions,
                "down_or_flat_sessions": down_sessions,
                "latest_bar": bars_payload[-1],
            },
            "bars": bars_payload,
            "recent_rows_table": list(reversed(bars_payload[-15:])),
            "ssr_svg": ssr_svg,
            "sparkline": build_sparkline_geometry(recent_series),
        }

    spark = build_sparkline_geometry(recent_series)
    if spark is None:
        return None

    close_bars = [
        {
            "date": pt.date,
            "close": pt.close,
            "close_fmt": _format_price(pt.close),
        }
        for pt in recent_series
    ]
    return {
        "mode": "close_only",
        "source": "Yahoo Finance (yfinance)",
        "symbol": symbol,
        "adjustment": "auto_adjust=True (dividend & split adjusted)",
        "interval": "1D (completed daily bars only)",
        "latest_completed_bar": latest_date,
        "historical_notice": (
            "Historical completed daily bars only — not live intraday quotes and not a forecast."
        ),
        "has_volume": False,
        "skipped_ohlc_bars": skipped_ohlc_bars,
        "ohlc_status_note": (
            "Open/High/Low columns were unavailable or incomplete for candlestick rendering; "
            "displaying adjusted Close line only without fabricating OHLC."
        ),
        "bars_count": spark["bars_count"],
        "start_date": spark["start_date"],
        "end_date": spark["end_date"],
        "min_close": spark["min_close"],
        "max_close": spark["max_close"],
        "min_close_formatted": spark["min_close_formatted"],
        "max_close_formatted": spark["max_close_formatted"],
        "window_change_formatted": spark["window_change_formatted"],
        "summary": {
            "bars_count": spark["bars_count"],
            "start_date": spark["start_date"],
            "end_date": spark["end_date"],
            "period_high_formatted": spark["max_close_formatted"],
            "period_low_formatted": spark["min_close_formatted"],
            "window_change_formatted": spark["window_change_formatted"],
        },
        "bars": close_bars,
        "recent_rows_table": [],
        "ssr_svg": None,
        "sparkline": spark,
    }
