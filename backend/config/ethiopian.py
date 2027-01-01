"""Gregorian to Ethiopian date conversion. Dates are always stored as Gregorian."""
import datetime

MONTHS = ["Meskerem", "Tikimt", "Hidar", "Tahsas", "Tir", "Yekatit", "Megabit", "Miyazya", "Ginbot", "Sene",
          "Hamle", "Nehase", "Pagume"]
EPOCH = 2796  # ordinal of 1 Meskerem of year 1


def to_ethiopian(date):
    """(year, month, day). Every fourth year (year % 4 == 3) has six days in Pagume."""
    days = date.toordinal() - EPOCH
    year = (4 * days + 1463) // 1461
    day_of_year = days - (365 * (year - 1) + year // 4)
    return year, day_of_year // 30 + 1, day_of_year % 30 + 1


def format_date(date, calendar="both"):
    if not date:
        return ""
    gregorian = f"{date.day} {date:%B %Y}"
    year, month, day = to_ethiopian(date)
    ethiopian = f"{day} {MONTHS[month - 1]} {year} E.C."
    return {"gregorian": gregorian, "ethiopian": ethiopian}.get(calendar, f"{gregorian} ({ethiopian})")


def from_ethiopian(year, month, day):
    return datetime.date.fromordinal(EPOCH + 365 * (year - 1) + year // 4 + 30 * (month - 1) + day - 1)


def months_between(start, end, calendar="ethiopian"):
    """[(key, name, first day, last day)] of the months that touch these dates. Pagume has five or six days and is left out."""
    rows = []
    if calendar == "ethiopian":
        year, month, _ = to_ethiopian(start)
        while (first := from_ethiopian(year, month, 1)) <= end:
            if month < 13:
                rows.append((f"e{year}-{month:02d}", f"{MONTHS[month - 1]} {year}", first, from_ethiopian(year, month, 30)))
            year, month = (year, month + 1) if month < 13 else (year + 1, 1)
        return rows
    year, month = start.year, start.month
    while (first := datetime.date(year, month, 1)) <= end:
        year, month = (year, month + 1) if month < 12 else (year + 1, 1)
        rows.append((f"g{first:%Y-%m}", f"{first:%B %Y}", first, datetime.date(year, month, 1) - datetime.timedelta(1)))
    return rows
