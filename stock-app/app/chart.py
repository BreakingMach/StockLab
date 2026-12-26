"""SVG sparkline geometry helper for recent completed daily adjusted-close prices."""

from __future__ import annotations

from app.features import PricePoint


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
    window_change_pct = ((last_close / first_close) - 1.0) * 100.0 if first_close > 0 else 0.0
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
