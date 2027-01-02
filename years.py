"""Draw the all-years card: every contribution so far, in counts and shapes.

    python years.py

Reads days.json, which city.py --fetch keeps up to date, and writes
years-light.svg and years-dark.svg. Everything on the card comes from the daily
contribution counts, so a new day, month or year needs no change here.
"""
import datetime as dt
import math
import os

from city import FONT, ROOT, THEMES, load, text

W, PAD = 840, 28
SPAN = W - 2 * PAD
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def longest_run(active):
    """The most days in a row, and the day that run ended."""
    best, run, before = (0, None), 0, None
    for day in sorted(active):
        run = run + 1 if before and (day - before).days == 1 else 1
        best, before = max(best, (run, day), key=lambda item: item[0]), day
    return best


def nice(top):
    """A round step that puts two to five lines under the top of a scale."""
    step = 10 ** math.floor(math.log10(max(top, 1)))
    return next((step * part for part in (0.2, 0.5, 1) if top / (step * part) <= 5), step * 2)


def day_name(day):
    return f"{day.day} {day:%B %Y}"


def column(x, base, width, height, fill):
    r = min(4, width / 2, height)
    return (f'<path d="M{x:.1f},{base:.1f}v-{height - r:.1f}q0,-{r:.1f} {r:.1f},-{r:.1f}h{width - 2 * r:.1f}'
            f'q{r:.1f},0 {r:.1f},{r:.1f}v{height - r:.1f}z" fill="{fill}"/>')


def bar(x, y, width, height, fill):
    r = min(4, width)
    return (f'<path d="M{x:.1f},{y:.1f}h{width - r:.1f}q{r:.1f},0 {r:.1f},{r:.1f}v{height - 2 * r:.1f}'
            f'q0,{r:.1f} -{r:.1f},{r:.1f}h-{width - r:.1f}z" fill="{fill}"/>')


def draw(daily, t):
    active = {day: count for day, count in daily.items() if count}
    first, today = min(active), max(daily)
    years = range(first.year, today.year + 1)
    fill = t["ramp"][2]
    out = [text(PAD, 50, f"{first.year} to today" if len(years) > 1 else str(first.year), 20, t["ink"], 600),
           text(PAD, 70, f"{day_name(first)} to {day_name(today)}. Everything GitHub counts, in public and private repositories.", 13, t["ink2"])]

    # headline numbers
    busiest = max(active, key=active.get)
    run, _ = longest_run(active)
    out += [text(PAD, 104, "Contributions", 12, t["ink2"]), text(PAD, 150, f"{sum(active.values()):,}", 48, t["ink"], 600)]
    for x, name, value, note in [(260, "Active days", f"{len(active):,}", f"of {(today - first).days + 1:,}"),
                                 (400, "Longest streak", f"{run:,}", "days in a row"),
                                 (540, "Busiest day", f"{active[busiest]:,}", day_name(busiest)),
                                 (700, "This year", f"{sum(c for d, c in active.items() if d.year == today.year):,}", "so far")]:
        out += [text(x, 104, name, 12, t["ink2"]), text(x, 134, value, 24, t["ink"], 600), text(x, 151, note, 11, t["muted"])]

    # one column for each month since the first
    months = [(y, m) for y in years for m in range(1, 13) if (first.year, first.month) <= (y, m) <= (today.year, today.month)]
    total = dict.fromkeys(months, 0)
    for day, count in active.items():
        total[day.year, day.month] += count
    top, base, tall, left = max(total.values()), 342, 120, PAD + 40
    slot = (W - PAD - left) / len(months)
    wide = min(24, max(1, slot - 2))
    out.append(text(PAD, 192, "Contributions per month", 14, t["ink"], 600))
    step = nice(top)
    for line in range(int(top // step) + 1):
        y = base - tall * line * step / top
        out += [f'<path d="M{left},{y:.1f}H{W - PAD}" stroke="{t["lot"]}" stroke-width="1"/>',
                text(left - 8, y + 4, f"{int(line * step):,}", 11, t["muted"], anchor="end")]
    every = -(-len(years) // 12)  # name at most twelve years
    for index, month in enumerate(months):
        x = left + index * slot
        if total[month]:
            out.append(column(x + (slot - wide) / 2, base, wide, max(1, tall * total[month] / top), fill))
        if (index == 0 or month[1] == 1) and (month[0] - first.year) % every == 0:
            end = x > W - PAD - 26
            out.append(text(W - PAD if end else x, base + 18, month[0], 11, t["muted"], anchor="end" if end else "start"))
        if total[month] == top:
            label = min(max(x + slot / 2, left + 50), W - PAD - 50)
            out.append(text(label, base - tall - 8, f"{top:,} in {dt.date(*month, 1):%b %Y}", 11, t["ink2"], 600, "middle"))

    # one bar for each year
    head = 400
    out += [text(PAD, head, "Contributions per year", 14, t["ink"], 600)]
    sums = {year: sum(c for d, c in active.items() if d.year == year) for year in years}
    for index, year in enumerate(reversed(years)):
        y = head + 20 + index * 24
        width = 250 * sums[year] / max(sums.values())
        out.append(text(PAD, y + 12, year, 12, t["ink2"]))
        if width:
            out.append(bar(PAD + 44, y, max(2, width), 16, fill))
        out.append(text(PAD + 52 + width, y + 12, f"{sums[year]:,}", 12, t["ink"]))

    # weekday by month, as an average so that years in progress count fairly
    x0, cell, high = 474, 28, 20
    out += [text(436, head, "When it happens", 14, t["ink"], 600), text(W - PAD, head, "average per day, all years", 12, t["muted"], anchor="end")]
    seen, made = {}, {}
    for day, count in daily.items():
        if day >= first:
            key = day.weekday(), day.month
            seen[key], made[key] = seen.get(key, 0) + 1, made.get(key, 0) + count
    mean = {key: made[key] / seen[key] for key in seen}
    most = max(mean.values())
    for weekday in range(7):
        y = head + 20 + weekday * (high + 2)
        out.append(text(x0 - 8, y + 14, WEEKDAYS[weekday], 11, t["muted"], anchor="end"))
        for month in range(1, 13):
            value = mean.get((weekday, month), 0)
            shade = t["ramp"][min(4, int(5 * math.sqrt(value / most)))] if value else t["lot"]
            out.append(f'<rect x="{x0 + (month - 1) * cell:.1f}" y="{y}" width="{cell - 2}" height="{high}" rx="3" fill="{shade}"/>')
    under = head + 20 + 7 * (high + 2)
    for month in range(1, 13):
        out.append(text(x0 + (month - 1) * cell + cell / 2 - 1, under + 12, dt.date(2024, month, 1).strftime("%b"), 11, t["muted"], anchor="middle"))
    out.append(text(W - PAD - 5 * 16 - 40, under + 37, "fewer", 11, t["muted"], anchor="end"))
    for index, shade in enumerate(t["ramp"]):
        out.append(f'<rect x="{W - PAD - 5 * 16 - 34 + index * 16}" y="{under + 27}" width="14" height="12" rx="2" fill="{shade}"/>')
    out.append(text(W - PAD, under + 37, "more", 11, t["muted"], anchor="end"))

    H = max(under + 40, head + 20 + len(years) * 24) + 46
    out.append(text(PAD, H - 18, "Updated every day from my contribution calendar. Finished years are kept as they were.", 11, t["muted"]))
    return "\n".join([f"<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 {W} {H}\" width=\"{W}\" height=\"{H}\" font-family='{FONT}' role=\"img\" "
                      f'aria-label="All my years so far: {sum(active.values()):,} contributions on {len(active):,} days">',
                      f'<rect width="{W}" height="{H}" rx="12" fill="{t["surface"]}"/>', *out, "</svg>"])


def main():
    daily = {dt.date.fromisoformat(day): count for day, count in load().items()}
    for name, theme in THEMES.items():
        with open(os.path.join(ROOT, f"years-{name}.svg"), "w", encoding="utf-8") as handle:
            handle.write(draw(daily, theme))


if __name__ == "__main__":
    main()
