"""
Monastic Teacher Catalog, Era Determination, and Episode Metadata Parsing.
"""

import html
import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

# Era classifications based on temporal vocal drift and recording media transitions
ERA_ANALOG = "1997_2003"        # Cassette recordings, higher pitch, faster cadence
ERA_EARLY_DIGITAL = "2004_2014"  # Early digital compression, intermediate cadence
ERA_HIGH_DEF = "2015_2026"       # Modern boundary microphones, mature timbre

KNOWN_TEACHERS = [
    {
        "slug": "ajahn_brahmali",
        "display_name": "Ajahn Brahmali",
        "patterns": [r"\bbrahmali\b", r"\bbramali\b"],
        "default_role": "monastic_primary",
        "color": "#ea580c",
    },
    {
        "slug": "ajahn_brahm",
        "display_name": "Ajahn Brahm",
        "patterns": [
            r"brahmavamso",
            r"\bajahn\s+brahm\b",
            r"\bbrahm\b(?!ali)",
            r"\bajahn\s+bram\b",
            r"\bbram\b(?!ali)",
        ],
        "default_role": "monastic_primary",
        "color": "#f59e0b",
    },
    {
        "slug": "ajahn_hasapanna",
        "display_name": "Ajahn Hasapanna",
        "patterns": [r"(?:ajahn|ayya)\s+hasapanna\b", r"\bhasapanna\b"],
        "default_role": "monastic_primary",
        "color": "#ec4899",
    },
    {
        "slug": "venerable_sunyo",
        "display_name": "Venerable Sunyo",
        "patterns": [r"(?:venerable|ven|ajahn)\s+sunyo\b", r"\bsunyo\b"],
        "default_role": "monastic_primary",
        "color": "#eab308",
    },
    {
        "slug": "bhante_sujato",
        "display_name": "Bhante Sujato",
        "patterns": [r"(?:bhante|ajahn)\s+sujato\b", r"\bsujato\b"],
        "default_role": "monastic_primary",
        "color": "#10b981",
    },
    {
        "slug": "ayya_vayama",
        "display_name": "Ayya Vayama",
        "patterns": [r"(?:ayya|ayye|ajahn)\s+vayama\b"],
        "default_role": "monastic_primary",
        "color": "#a855f7",
    },
    {
        "slug": "ajahn_khemavaro",
        "display_name": "Ajahn Khemavaro",
        "patterns": [r"(?:ajahn|venerable)\s+khemavaro\b", r"\bkhemavaro\b"],
        "default_role": "monastic_primary",
        "color": "#14b8a6",
    },
    {
        "slug": "ajahn_appicchato",
        "display_name": "Ajahn Appicchato",
        "patterns": [r"(?:ajahn|venerable|ven)\s+appic+h?ato\b", r"\bappic+h?ato\b"],
        "default_role": "monastic_primary",
        "color": "#06b6d4",
    },
    {
        "slug": "ajahn_santutthi",
        "display_name": "Ajahn Santutthi",
        "patterns": [r"(?:ajahn|venerable|ven)\s+santut+hi\b", r"\bsantut+hi\b"],
        "default_role": "monastic_primary",
        "color": "#d97706",
    },
    {
        "slug": "ayya_karunika",
        "display_name": "Ayya Karunika",
        "patterns": [r"(?:ayya|ayye)\s+karunika\b", r"\bkarunika\b"],
        "default_role": "monastic_primary",
        "color": "#f43f5e",
    },
    {
        "slug": "ayya_seri",
        "display_name": "Ayya Seri",
        "patterns": [r"(?:ayya|ayye)\s+seri\b", r"\bseri\b"],
        "default_role": "monastic_primary",
        "color": "#8b5cf6",
    },
    {
        "slug": "bhante_gunaratana",
        "display_name": "Bhante Gunaratana",
        "patterns": [r"gunaratana\b", r"\bbhante\s+g\b"],
        "default_role": "monastic_primary",
        "color": "#b45309",
    },
    {
        "slug": "venerable_cittapalo",
        "display_name": "Venerable Cittapalo",
        "patterns": [r"(?:venerable|ven|bhante|ajahn)\s+cittapalo\b", r"\bcittapalo\b"],
        "default_role": "monastic_primary",
        "color": "#0284c7",
    },
    {
        "slug": "venerable_nitho",
        "display_name": "Venerable Nitho",
        "patterns": [r"(?:venerable|ven|bhante|ajahn)\s+nitho\b", r"\bnitho\b"],
        "default_role": "monastic_primary",
        "color": "#059669",
    },
    {
        "slug": "ayya_visuddhi",
        "display_name": "Ayya Visuddhi",
        "patterns": [r"(?:ayya|ayye)\s+visuddhi\b", r"\bvisuddhi\b"],
        "default_role": "monastic_primary",
        "color": "#d946ef",
    },
    {
        "slug": "venerable_jhanarato",
        "display_name": "Venerable Jhanarato",
        "patterns": [r"(?:venerable|ven|bhante|ajahn)\s+jhanarato\b", r"\bjhanarato\b"],
        "default_role": "monastic_primary",
        "color": "#6366f1",
    },
    {
        "slug": "ajahn_dhiravamso",
        "display_name": "Ajahn Dhiravamso",
        "patterns": [r"(?:ajahn|venerable|ven)\s+dh?iravamso\b", r"\bdh?iravamso\b"],
        "default_role": "monastic_primary",
        "color": "#ca8a04",
    },
    {
        "slug": "venerable_ekaggata",
        "display_name": "Venerable Ekaggata",
        "patterns": [r"(?:venerable|ven|bhante|ajahn)\s+ekag+at+a\b", r"\bekag+at+a\b"],
        "default_role": "monastic_primary",
        "color": "#0d9488",
    },
    {
        "slug": "venerable_munissara",
        "display_name": "Venerable Munissara",
        "patterns": [r"(?:venerable|ven|bhante|ajahn)\s+munissara\b", r"\bmunissara\b"],
        "default_role": "monastic_primary",
        "color": "#4f46e5",
    },
    {
        "slug": "bhante_akaliko",
        "display_name": "Bhante Akaliko",
        "patterns": [r"(?:bhante|venerable|ven|ajahn)\s+akaliko\b", r"\bakaliko\b"],
        "default_role": "monastic_primary",
        "color": "#16a34a",
    },
    {
        "slug": "ajahn_chandako",
        "display_name": "Ajahn Chandako",
        "patterns": [r"(?:ajahn|venerable|ven)\s+chandako\b", r"\bchandako\b"],
        "default_role": "monastic_primary",
        "color": "#c2410c",
    },
    {
        "slug": "ajahn_kassapa",
        "display_name": "Ajahn Kassapa",
        "patterns": [r"(?:ajahn|venerable|ven)\s+kassapa\b", r"\bkassapa\b"],
        "default_role": "monastic_primary",
        "color": "#9333ea",
    },
    {
        "slug": "ajahn_sangharatana",
        "display_name": "Ajahn Sangharatana",
        "patterns": [r"(?:ajahn|venerable|ven)\s+sangharatana\b", r"\bsangharatana\b"],
        "default_role": "monastic_primary",
        "color": "#e11d48",
    },
    {
        "slug": "ajahn_pasada",
        "display_name": "Ajahn Pasada",
        "patterns": [r"(?:ajahn|venerable|ven)\s+pasada\b", r"\bpasada\b"],
        "default_role": "monastic_primary",
        "color": "#2563eb",
    },
    {
        "slug": "venerable_bodhidhaja",
        "display_name": "Venerable Bodhidhaja",
        "patterns": [r"(?:venerable|ven|bhante|ajahn)\s+bodhidhaja\b", r"\bbodhidhaja\b"],
        "default_role": "monastic_primary",
        "color": "#38bdf8",
    },
    {
        "slug": "venerable_buddharakkhita",
        "display_name": "Venerable Buddharakkhita",
        "patterns": [r"(?:venerable|ven|bhante|ajahn)\s+buddharakkhita\b", r"\bbuddharakkhita\b"],
        "default_role": "monastic_primary",
        "color": "#0891b2",
    },
    {
        "slug": "ajahn_cunda",
        "display_name": "Ajahn Cunda",
        "patterns": [r"(?:ajahn|bhante|venerable)\s+cunda\b"],
        "default_role": "monastic_primary",
        "color": "#65a30d",
    },
    {
        "slug": "ajahn_nissarano",
        "display_name": "Ajahn Nissarano",
        "patterns": [r"(?:ajahn|venerable)\s+nissarano\b", r"\bnissarano\b"],
        "default_role": "monastic_primary",
        "color": "#7c3aed",
    },
    {
        "slug": "ajahn_dhammasiha",
        "display_name": "Ajahn Dhammasiha",
        "patterns": [r"(?:ajahn|venerable)\s+dhammasiha\b", r"\bdhammasiha\b"],
        "default_role": "monastic_primary",
        "color": "#b91c1c",
    },
    {
        "slug": "ajahn_mudito",
        "display_name": "Ajahn Mudito",
        "patterns": [r"(?:ajahn|venerable|ven)\s+mudito\b", r"\bmudito\b"],
        "default_role": "monastic_primary",
        "color": "#84cc16",
    },
    {
        "slug": "ajahn_mudu",
        "display_name": "Ajahn Mudu",
        "patterns": [r"(?:ajahn|venerable|ven)\s+mudu\b"],
        "default_role": "monastic_primary",
        "color": "#10b981",
    },
    {
        "slug": "venerable_radha",
        "display_name": "Venerable Radha",
        "patterns": [r"(?:venerable|ven|bhante)\s+radha\b"],
        "default_role": "monastic_primary",
        "color": "#0284c7",
    },
    {
        "slug": "venerable_nibbuto",
        "display_name": "Venerable Nibbuto",
        "patterns": [r"(?:venerable|ven|bhante|ajahn)\s+nibbuto\b", r"\bnibbuto\b"],
        "default_role": "monastic_primary",
        "color": "#0d9488",
    },
    {
        "slug": "venerable_ananda",
        "display_name": "Venerable Ananda",
        "patterns": [r"(?:venerable|ven|bhante)\s+ananda\b"],
        "default_role": "monastic_primary",
        "color": "#64748b",
    },
    {
        "slug": "venerable_upasama",
        "display_name": "Venerable Upasama",
        "patterns": [r"(?:venerable|ven|ajahn)\s+upasama\b"],
        "default_role": "monastic_primary",
        "color": "#d97706",
    },
    {
        "slug": "venerable_jhayako",
        "display_name": "Venerable Jhayako",
        "patterns": [r"(?:venerable|ven|bhante)\s+jhayako\b"],
        "default_role": "monastic_primary",
        "color": "#9333ea",
    },
    {
        "slug": "ajahn_chah",
        "display_name": "Ajahn Chah",
        "patterns": [r"ajahn\s+chah\b", r"acha?n\s+chah?\b"],
        "default_role": "monastic_primary",
        "color": "#78350f",
    },
]


def determine_era(year: int) -> str:
    """Returns the acoustic era tag based on the recording year."""
    if year <= 2003:
        return ERA_ANALOG
    elif 2004 <= year <= 2014:
        return ERA_EARLY_DIGITAL
    else:
        return ERA_HIGH_DEF


def extract_recording_year(text: str, fallback_year: int = 2010) -> int:
    """
    Extracts the true recording year from an episode title or filename for
    acoustic era determination, handling backfilled talks whose upload date
    prefix differs from the trailing recording date (e.g. `_14_12_2003.mp3`).
    """
    # 1. Trailing numeric date DD_MM_YYYY or DD-MM-YYYY (e.g. _14_12_2003, _28_03_2004)
    m_num = re.search(r"(?:^|[_\-\s])(0?[1-9]|[12]\d|3[01])[_\-](0?[1-9]|1[0-2])[_\-](19\d\d|20\d\d)(?:$|[_\-\s\.])", text)
    if m_num:
        return int(m_num.group(3))

    # 2. Spelled-out month + year (e.g. 15_august_2001, november_2011, 10_nov_2024)
    for m_word in re.finditer(r"(?:^|[_\-\s])([A-Za-z]+)[_\-\s]+(19\d\d|20\d\d)(?:$|[_\-\s\.])", text):
        if m_word.group(1).lower() in MONTH_MAP:
            return int(m_word.group(2))

    # 3. Retreat / series year inside filename after leading YYYY-MM-DD_ upload prefix
    stripped = re.sub(r"^(19\d\d|20\d\d)[_\-]\d{2}[_\-]\d{2}[_\-]+", "", text)
    m_inner_yr = re.search(r"(?:^|[_\-\s])(199\d|20[012]\d)(?:$|[_\-\s\.])", stripped)
    if m_inner_yr:
        return int(m_inner_yr.group(1))

    # 4. Leading year prefix
    m_lead = re.match(r"^(199\d|20[012]\d)(?:$|[_\-\s\.])", text)
    if m_lead:
        return int(m_lead.group(1))

    return fallback_year


def identify_all_teachers(text: str) -> List[Tuple[str, str]]:
    """Identifies all matching teachers from text metadata like episode title or filename."""
    lower_text = text.lower().replace("_", " ")
    results = []
    seen = set()
    for teacher in KNOWN_TEACHERS:
        for pattern in teacher["patterns"]:
            if re.search(pattern, lower_text):
                slug = teacher["slug"]
                if slug not in seen and slug != "unknown_teacher":
                    seen.add(slug)
                    results.append((slug, teacher["display_name"]))
                break
    return results


def identify_primary_teacher(text: str) -> Tuple[str, str]:
    """Identifies teacher from text metadata like episode title or filename."""
    lower_text = text.lower().replace("_", " ")
    for teacher in KNOWN_TEACHERS:
        for pattern in teacher["patterns"]:
            if re.search(pattern, lower_text):
                return teacher["slug"], teacher["display_name"]
    return "unknown_teacher", "Unknown Teacher"


MONTH_MAP = {
    "january": "01", "jan": "01",
    "february": "02", "feb": "02",
    "march": "03", "mar": "03",
    "april": "04", "apr": "04",
    "may": "05",
    "june": "06", "jun": "06",
    "july": "07", "jul": "07",
    "august": "08", "aug": "08",
    "september": "09", "sep": "09", "sept": "09",
    "october": "10", "oct": "10",
    "november": "11", "nov": "11",
    "december": "12", "dec": "12",
}

NON_ENGLISH_PATTERNS = [
    r"\b(?:in\s+)?thai(?:\s+language)?\b",
    r"\b(?:with\s+)?sinhalese(?:\s+translation)?\b",
    r"\b(?:in\s+)?sinhala(?:\s+language)?\b",
    r"\b(?:in\s+)?chinese(?:\s+language)?\b",
    r"\bmandarin\b",
    r"\bcantonese\b",
    r"\bvietnamese\b",
    r"\bburmese\b",
    r"\bwith\s+\w+\s+translation\b",
    r"[\u0e00-\u0e7f]",  # Thai Unicode range
    r"[\u4e00-\u9fff]",  # Chinese Unicode range
    r"[\u0d80-\u0dff]",  # Sinhala Unicode range
]
_NON_ENGLISH_REGEX = re.compile("|".join(NON_ENGLISH_PATTERNS), re.IGNORECASE)


def is_english_talk(title: str) -> bool:
    """Returns True if the talk title does not indicate non-English language or translation."""
    return not bool(_NON_ENGLISH_REGEX.search(title))


def clean_slug(text: str) -> str:
    """
    Normalizes unicode strings (e.g. Pali diacritics: ā -> a, ṇ -> n, ḍ -> d)
    into clean, lowercase, underscore-separated ASCII slugs.
    """
    text = html.unescape(text)
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_only = decomposed.encode("ascii", "ignore").decode("ascii")
    lowered = ascii_only.lower()
    slug = re.sub(r"[^a-z0-9]+", "_", lowered)
    return slug.strip("_")


to_ascii_slug = clean_slug  # Backward-compatible alias


def extract_talk_date_info(title: str, upload_date: str) -> Tuple[str, str, str]:
    """
    Extracts `(year, yyyy-mm-dd, date_source)` for a talk.
    Prioritizes explicit dates embedded in the title (including DD-MM-YYYY and
    DD Month YYYY) over upload_date so backfilled/re-uploaded talks keep their
    true talk date. `date_source` is one of:
    'title_full', 'title_month', 'title_year', 'upload_date', or 'unknown'.
    """
    title = html.unescape(title or "")

    # 1a. Explicit full date in title: e.g. 15 August 2001, 26th April 2003, 27 November 2025
    m_full_date = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\s+(19\d\d|20\d\d)\b", title)
    if m_full_date:
        day = m_full_date.group(1).zfill(2)
        mon_name = m_full_date.group(2).lower()
        yr = m_full_date.group(3)
        if mon_name in MONTH_MAP:
            return yr, f"{yr}-{MONTH_MAP[mon_name]}-{day}", "title_full"

    # 1b. Explicit numeric DD-MM-YYYY / DD/MM/YYYY / DD.MM.YYYY in title (e.g. | 13-11-2011)
    m_dmy = re.search(r"(?:^|[\s|_\-])(0?[1-9]|[12]\d|3[01])[-/.](0?[1-9]|1[0-2])[-/.](19\d\d|20\d\d)(?:$|[\s|_\-.])", title)
    if m_dmy:
        day = m_dmy.group(1).zfill(2)
        mon = m_dmy.group(2).zfill(2)
        yr = m_dmy.group(3)
        return yr, f"{yr}-{mon}-{day}", "title_full"

    # 1c. Explicit ISO YYYY-MM-DD in title
    m_ymd = re.search(r"(?:^|[\s|_\-])(19\d\d|20\d\d)-(0?[1-9]|1[0-2])-(0?[1-9]|[12]\d|3[01])(?:$|[\s|_\-.])", title)
    if m_ymd:
        yr = m_ymd.group(1)
        mon = m_ymd.group(2).zfill(2)
        day = m_ymd.group(3).zfill(2)
        return yr, f"{yr}-{mon}-{day}", "title_full"

    # 2a. Month + Year: e.g. November 2011, October 2013
    m_mon_yr = re.search(r"\b([A-Za-z]+)\s+(19\d\d|20\d\d)\b", title)
    if m_mon_yr:
        mon_name = m_mon_yr.group(1).lower()
        yr = m_mon_yr.group(2)
        if mon_name in MONTH_MAP:
            return yr, f"{yr}-{MONTH_MAP[mon_name]}-01", "title_month"

    # 2b. Year + Month: e.g. 2026 June | Weekend Meditation Retreat
    m_yr_mon = re.search(r"\b(19\d\d|20\d\d)\s+([A-Za-z]+)\b", title)
    if m_yr_mon:
        yr = m_yr_mon.group(1)
        mon_name = m_yr_mon.group(2).lower()
        if mon_name in MONTH_MAP:
            return yr, f"{yr}-{MONTH_MAP[mon_name]}-01", "title_month"

    # 3. Series or title starting with year: e.g. 2017 Rains Retreat, 1997 9 Day Retreat
    m_start_yr = re.match(r"^(19\d\d|20\d\d)\b", title)
    if m_start_yr:
        yr = m_start_yr.group(1)
        if upload_date and len(upload_date) == 8 and upload_date.startswith(yr):
            return yr, f"{yr}-{upload_date[4:6]}-{upload_date[6:8]}", "title_year"
        return yr, f"{yr}-01-01", "title_year"

    # 4. Standalone year at end of title: e.g. ... | 1997
    m_end_yr = re.search(r"\|\s*(19\d\d|20\d\d)\s*$", title)
    if m_end_yr:
        yr = m_end_yr.group(1)
        if upload_date and len(upload_date) == 8 and upload_date.startswith(yr):
            return yr, f"{yr}-{upload_date[4:6]}-{upload_date[6:8]}", "title_year"
        return yr, f"{yr}-01-01", "title_year"

    # Fallback to upload_date
    clean_up = re.sub(r"[^0-9]", "", upload_date or "")
    if len(clean_up) >= 8:
        yr = clean_up[:4]
        return yr, f"{yr}-{clean_up[4:6]}-{clean_up[6:8]}", "upload_date"
    if len(clean_up) >= 4:
        yr = clean_up[:4]
        return yr, yr, "upload_date"
    return "unknown_year", "unknown_year", "unknown"


def extract_year_and_date(title: str, upload_date: str) -> Tuple[str, str]:
    """
    Extracts the true talk year and yyyy-mm-dd date prefix.
    Detects dates or years in the title for older releases / backfilled talks,
    falling back to upload_date.
    """
    yr, d_prefix, _ = extract_talk_date_info(title, upload_date)
    return yr, d_prefix


def parse_episode_metadata(title: str, upload_date: str) -> Tuple[str, str, str]:
    """
    Parses an episode title into a (year, series_folder, clean_filename) tuple.
    Extracts true talk year, series, part tags (padded), and normalized ASCII slug.
    """
    title = html.unescape(title)
    talk_year, date_prefix = extract_year_and_date(title, upload_date)

    m_fraction = re.search(r"^(.*?)\s*\((\d+)/(\d+)\)(.*)$", title)
    m_part = re.search(r"^(.*?)\s*-\s*Part\s+(\d+)/(\d+)(.*)$", title, re.IGNORECASE)
    m_lead_frac = re.search(r"^(.*?)\|\s*(\d+)/(\d+)\s+(Retreat.*)$", title, re.IGNORECASE)
    m_day = re.search(r"^(.*?\bRetreat\b)\s*-\s*Day\s+(\d+)(.*)$", title, re.IGNORECASE)

    if m_fraction:
        series_raw, cur_str, total_str, remainder = m_fraction.groups()
        pad = len(total_str)
        part_tag = f"{cur_str.zfill(pad)}_{total_str}"
        series_folder = clean_slug(series_raw.replace("|", " "))
        remainder_slug = clean_slug(remainder)
        parts = [date_prefix, series_folder, part_tag, remainder_slug]
        filename = "_".join(p for p in parts if p)
        return talk_year, series_folder, filename

    if m_part:
        series_raw, cur_str, total_str, remainder = m_part.groups()
        pad = len(total_str)
        part_tag = f"part_{cur_str.zfill(pad)}_{total_str}"
        series_folder = clean_slug(series_raw.replace("|", " "))
        remainder_slug = clean_slug(remainder)
        parts = [date_prefix, series_folder, part_tag, remainder_slug]
        filename = "_".join(p for p in parts if p)
        return talk_year, series_folder, filename

    if m_lead_frac:
        pre_series, cur_str, total_str, post_series = m_lead_frac.groups()
        pad = len(total_str)
        part_tag = f"{cur_str.zfill(pad)}_{total_str}"
        series_folder = clean_slug(f"{pre_series} {post_series}")
        parts = [date_prefix, series_folder, part_tag]
        filename = "_".join(p for p in parts if p)
        return talk_year, series_folder, filename

    if m_day:
        series_raw, day_str, remainder = m_day.groups()
        part_tag = f"day_{day_str.zfill(2)}"
        series_folder = clean_slug(series_raw.replace("|", " "))
        remainder_slug = clean_slug(remainder)
        parts = [date_prefix, series_folder, part_tag, remainder_slug]
        filename = "_".join(p for p in parts if p)
        return talk_year, series_folder, filename

    clean_title = clean_slug(title)
    parts = [date_prefix, clean_title]
    filename = "_".join(p for p in parts if p)
    return talk_year, "standalone", filename


def _clean_series_title(raw: str) -> str:
    """Normalizes whitespace and strips trailing separators from a parsed series title."""
    cleaned = re.sub(r"\s+", " ", raw).strip()
    cleaned = re.sub(r"[\s|:\-]+$", "", cleaned).strip()
    cleaned = re.sub(r"\s*\|\s*", " | ", cleaned)
    return cleaned


def parse_series_info(title: str, upload_date: str = "") -> Optional[Dict[str, Any]]:
    """
    Extracts structured talk series metadata from an episode title and upload date.
    Returns None for standalone talks, or a dict with:
      - series_title: Human-readable series name
      - base_slug: Normalized ASCII slug of the series name (without teacher/part)
      - part_number: Integer part/day number
      - expected_parts: Integer total parts if known (e.g. from 1/N), else None
      - talk_year: Extracted true talk year (int or None)
      - talk_date: Extracted true talk date yyyy-mm-dd (or year string)
      - date_source: 'title_full' | 'title_month' | 'title_year' | 'upload_date' | 'unknown'
      - is_retreat: True if this is a retreat / rains series (event-anchored)
    """
    raw_title = html.unescape(title or "").strip()
    if not raw_title:
        return None

    talk_year_str, talk_date, date_source = extract_talk_date_info(raw_title, upload_date)
    talk_year = int(talk_year_str) if str(talk_year_str).isdigit() else None

    series_raw: Optional[str] = None
    part_num: Optional[int] = None
    total_num: Optional[int] = None

    # 1. Leading fraction inside retreat title: "2016 June | 1/26 Sutta Retreat - ..."
    m_lead_frac = re.search(r"^(.*?)\|\s*(\d+)/(\d+)\s+(Retreat.*)$", raw_title, re.IGNORECASE)
    # 2. "(part X of Y [and final episode])"
    m_part_of = re.search(
        r"^(.*?)\s*\(\s*part\s+(\d+)\s+of\s+(\d+)(?:\s+and\s+final\s+episode)?\s*\)(.*)$",
        raw_title,
        re.IGNORECASE,
    )
    # 3. "(X/Y)"
    m_fraction = re.search(r"^(.*?)\s*\((\d+)/(\d+)\)(.*)$", raw_title)
    # 4. "- Part X/Y" or "Part X/Y" or "(Part X/Y)"
    m_part_frac = re.search(
        r"^(.*?)(?:\s*-\s*|\s*\(\s*|\s+)part\s+(\d+)/(\d+)\s*\)?(.*)$",
        raw_title,
        re.IGNORECASE,
    )
    # 5. "Retreat - Day X" or "Month YYYY Day X"
    m_day = re.search(r"^(.*?\bRetreat\b)\s*-\s*Day\s+(\d+)(.*)$", raw_title, re.IGNORECASE)
    m_mon_day = re.search(r"^([A-Za-z]+\s+\d{4})\s+Day\s+(\d+)(.*)$", raw_title, re.IGNORECASE)
    # 6. "(part X)" or "- Part X" (open-ended ongoing series)
    m_part_open = re.search(
        r"^(.*?)(?:\s*\(\s*part\s+(\d+)\s*\)|\s*-\s*part\s+(\d+)\b)(.*)$",
        raw_title,
        re.IGNORECASE,
    )

    if m_lead_frac:
        pre_series, cur_str, total_str, post_series = m_lead_frac.groups()
        # Strip trailing topic after "Retreat -" if present (e.g. "Sutta Retreat - Introduction")
        retreat_head = re.split(r"\s+-\s+|\s*\|\s*", post_series, maxsplit=1)[0]
        series_raw = f"{pre_series.strip()} | {retreat_head.strip()}"
        part_num, total_num = int(cur_str), int(total_str)
    elif m_part_of:
        series_raw, cur_str, total_str, _ = m_part_of.groups()
        part_num, total_num = int(cur_str), int(total_str)
    elif m_fraction:
        series_raw, cur_str, total_str, _ = m_fraction.groups()
        part_num, total_num = int(cur_str), int(total_str)
    elif m_part_frac:
        series_raw, cur_str, total_str, _ = m_part_frac.groups()
        part_num, total_num = int(cur_str), int(total_str)
    elif m_day:
        series_raw, day_str, remainder = m_day.groups()
        day_val = int(day_str)
        m_sub = re.search(r"\(\s*part\s+(\d+)\s*\)", remainder, re.IGNORECASE)
        part_num = day_val * 100 + int(m_sub.group(1)) if m_sub else day_val
        total_num = None
    elif m_mon_day:
        series_raw, day_str, remainder = m_mon_day.groups()
        day_val = int(day_str)
        m_sub = re.search(r"\(\s*part\s+(\d+)\s*\)", remainder, re.IGNORECASE)
        part_num = day_val * 100 + int(m_sub.group(1)) if m_sub else day_val
        total_num = None
    elif m_part_open:
        raw_head, p1, p2, _ = m_part_open.groups()
        series_raw = raw_head
        part_num = int(p1 or p2)
        total_num = None
    else:
        return None

    series_title = _clean_series_title(series_raw)
    if not series_title:
        return None

    base_slug = clean_slug(series_title)
    if not base_slug:
        return None

    is_retreat = bool(re.search(r"\b(retreat|rains)\b", series_title, re.IGNORECASE))
    return {
        "series_title": series_title,
        "base_slug": base_slug,
        "part_number": part_num,
        "expected_parts": total_num,
        "talk_year": talk_year,
        "talk_date": talk_date,
        "date_source": date_source,
        "is_retreat": is_retreat,
    }
