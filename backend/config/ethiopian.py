"""Gregorian to Ethiopian date conversion. Dates are always stored as Gregorian."""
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
