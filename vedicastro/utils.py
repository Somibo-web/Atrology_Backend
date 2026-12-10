import pytz
from timezonefinder import TimezoneFinder
from datetime import datetime, date, timedelta
from dateutil.relativedelta import relativedelta
SIDEREAL_YEAR = 365.25636

## 
def clean_select_objects_split_str(input_str):
    """Rename and Clean certain chart objects like North, South Node and Fortuna"""
    cleaned_str = (input_str.strip('<').strip('>')
                          .replace("North Node", "Rahu")
                          .replace("South Node", "Ketu")
                          .replace("Pars Fortuna", "Fortuna"))
    return cleaned_str.split()

def utc_offset_str_to_float(utc_offset: str) -> float:
    hours, minutes = map(int, utc_offset.split(':'))
    return hours + minutes / 60.0 if utc_offset.startswith('+') else -1 * (abs(hours) + minutes / 60.0)


def pretty_data_table(named_tuple_data : list):
    """Converts a list of NamedTuple Collections to a PrettyTable"""
    from prettytable import PrettyTable
    # Create a PrettyTable instance
    table = PrettyTable()

    # Add field names (column headers)
    table.field_names = named_tuple_data[0]._fields 

    # Add rows
    for data in named_tuple_data:
        table.add_row(data)

    return table

def dms_to_decdeg(dms: str) -> float:
    """
    Converts DMS string like:
    - '0.46.40'
    - '15.33.20'
    - '0:46:40'
    into decimal degrees
    """

    if dms is None or dms == "":
        return 0.0

    # Normalize separator (dot or colon)
    if "." in dms:
        parts = dms.split(".")
    elif ":" in dms:
        parts = dms.split(":")
    else:
        # fallback: already decimal
        return float(dms)

    # Ensure 3 parts
    if len(parts) != 3:
        raise ValueError(f"Invalid DMS format: {dms}")

    deg = float(parts[0])
    minute = float(parts[1])
    second = float(parts[2])

    return deg + (minute / 60.0) + (second / 3600.0)


def dms_to_mins(dms_str: str):
    """
    This function converts a string input in Degrees:Mins:Secs to total minutes.
    """
    dms = dms_str.split(':')
    degrees = int(dms[0])
    minutes = int(dms[1])
    seconds = int(dms[2])
    total_minutes = degrees * 60 + minutes + seconds / 60
    return round(total_minutes, 2)  

def dms_difference(dms1_str: str, dms2_str: str):
    """
    This function computes the difference between two degree:mins:secs string objects
    and returns the difference as a degree:mins:secs string.
    """
    def dms_to_seconds(dms_str):
        dms = dms_str.split(':')
        degrees = int(dms[0])
        minutes = int(dms[1])
        seconds = int(dms[2])
        total_seconds = degrees * 3600 + minutes * 60 + seconds
        return total_seconds

    def seconds_to_dms(seconds):
        degrees = seconds // 3600
        seconds %= 3600
        minutes = seconds // 60
        seconds %= 60
        return f"{int(degrees)}:{int(minutes)}:{int(seconds)}"

    dms1_seconds = dms_to_seconds(dms1_str)
    dms2_seconds = dms_to_seconds(dms2_str)

    diff_seconds = abs(dms1_seconds - dms2_seconds)

    return seconds_to_dms(diff_seconds)


def convert_years_ymdhm(years):
    """
    This function converts decimal years into years, months, days, hours, and minutes.
    """
    # Constants
    months_per_year = 12
    days_per_month = 30  # Approximation
    hours_per_day = 24
    minutes_per_hour = 60

    # Compute the breakdown
    whole_years = int(years)
    months = (years - whole_years) * months_per_year
    whole_months = int(months)
    days = (months - whole_months) * days_per_month
    whole_days = int(days)
    hours = (days - whole_days) * hours_per_day
    whole_hours = int(hours)
    minutes = (hours - whole_hours) * minutes_per_hour
    whole_minutes = int(minutes)

    return whole_years, whole_months, whole_days, whole_hours, whole_minutes

def compute_new_date(start_date : tuple, diff_value : float, direction: str):
    """
    This function computes a new date and time given an initial date and time and a time difference.
    """
    # Unpack start_date and diff_params
    year, month, day, hour, minute = start_date

    minute_int = int(minute)
    second_int = int(round((minute - minute_int) * 60))

    # Add the seconds as a timedelta rather than passing them to the datetime
    # constructor.
    #
    # `round()` returns 60 whenever the fractional minute is >= 0.9917, and
    # datetime() rejects a second of 60 outright — "second must be in 0..59".
    # That was unreachable while callers only ever passed whole minutes; it
    # became reachable the moment the dasha chain started carrying its seconds
    # through this argument, and every chart 500'd on the first sub-period
    # that landed near a minute boundary.
    #
    # A timedelta rolls 60 into the next minute, and the hour and the day after
    # it, which is what the arithmetic meant in the first place.
    initial_date = datetime(
        int(year),
        int(month),
        int(day),
        int(hour),
        minute_int
    ) + timedelta(seconds=second_int)
    SIDEREAL_YEAR = 365.25636
    total_days = diff_value * SIDEREAL_YEAR
    time_difference = timedelta(days=total_days)

    # Compute new date
    if direction == 'backward':
        new_date = initial_date - time_difference
    elif direction == 'forward':
        new_date = initial_date + time_difference
    else:
        raise ValueError("direction must be either 'backward' or 'forward'")

    return new_date

def get_utc_offset(timezone_loc : str, date: datetime):
    """
    Returns the UTC offset as a timedelta for a given latitude, longitude, and date.
    
    Parameters:
    - timezone_loc (str) : The timezone location to compute tz info (Eg: America/New_York)
    - date (datetime): The date for which to find the UTC offset.
    
    Returns:
    - timedelta: UTC offset as a timedelta object.
    """
    # Get the timezone object
    timezone = pytz.timezone(timezone_loc)

    # Localize the date to the timezone
    localized_date = timezone.localize(date)

    # Get the UTC offset in seconds
    utc_offset_sec = localized_date.utcoffset().total_seconds()
    hours, remainder = divmod(abs(utc_offset_sec), 3600)
    minutes = remainder // 60

    # Format the offset as a string
    sign = "+" if utc_offset_sec >= 0 else "-"
    utc_offset_str = f"{sign}{int(hours):02}:{int(minutes):02}"    

    # Convert seconds to a timedelta
    utc_offset = timedelta(seconds=utc_offset_sec)


    return utc_offset_str, utc_offset


def _offset_str(td: timedelta) -> str:
    sec = td.total_seconds()
    hours, remainder = divmod(abs(sec), 3600)
    return f"{'+' if sec >= 0 else '-'}{int(hours):02}:{int(remainder // 60):02}"


def clock_change_check(timezone_loc: str, date: datetime) -> dict:
    """Is this local clock time one that never happened (the hour skipped when
    clocks go forward, or a whole skipped day such as Samoa's 30 Dec 2011) or one
    that happened twice (the hour repeated when clocks go back)?

    `get_utc_offset` silently reads such a time as STANDARD time (pytz's
    `is_dst=False`). That is kept — the chart is still cast — and this reports
    the case so a person can confirm which clock the birth time was read on.

    Returns {"birth_time_check": "OK" | "NONEXISTENT" | "AMBIGUOUS",
             "utc_offset_used": "+05:30",
             "utc_offset_alternative": None | "-04:00"}.
    """
    tz = pytz.timezone(timezone_loc)
    used = tz.localize(date, is_dst=False).utcoffset()
    other = tz.localize(date, is_dst=True).utcoffset()
    try:
        tz.localize(date, is_dst=None)
        state = "OK"
    except pytz.exceptions.NonExistentTimeError:
        state = "NONEXISTENT"
    except pytz.exceptions.AmbiguousTimeError:
        state = "AMBIGUOUS"
    if state == "OK":
        return {"birth_time_check": "OK", "utc_offset_used": _offset_str(used), "utc_offset_alternative": None}
    if other == used:
        # A skipped DAY (no daylight saving involved) has no second reading of the
        # clock: pytz gives the same offset both ways. Report the offsets either
        # side of the jump instead, so the alternative is real.
        before = tz.localize(date - timedelta(days=2)).utcoffset()
        after = tz.localize(date + timedelta(days=2)).utcoffset()
        other = after if before == used else before
    return {"birth_time_check": state, "utc_offset_used": _offset_str(used),
            "utc_offset_alternative": _offset_str(other) if other != used else None}