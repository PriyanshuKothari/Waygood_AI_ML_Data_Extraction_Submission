import json
import re
import time
from datetime import date
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup


# ============================================================
# CONFIG
# ============================================================

USER_AGENT = (
    "Waygood-DataExtractionIntern/1.0 "
    "(public educational data extraction)"
)

REQUEST_DELAY_SECONDS = 2
TIMEOUT_SECONDS = 20

HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept-Language": "en-US,en;q=0.9",
}

session = requests.Session()
session.headers.update(HEADERS)

ROBOTS_CACHE = {}

TODAY = date.today().isoformat()


# ============================================================
# TEXT HELPERS
# ============================================================

def clean_text(text):
    """Normalize whitespace."""

    if text is None:
        return None

    text = re.sub(r"\s+", " ", str(text))
    text = text.strip()

    return text if text else None


def element_text(element):
    """Get normalized text from a BeautifulSoup element."""

    if element is None:
        return None

    return clean_text(
        element.get_text(" ", strip=True)
    )


def absolute_url(base_url, value):
    """Convert a relative URL into an absolute URL."""

    if not value:
        return None

    return urljoin(base_url, value)


# ============================================================
# ROBOTS.TXT
# ============================================================

def is_allowed(url):
    """
    Check robots.txt before scraping.

    If robots.txt cannot be read, fail closed.
    """

    parsed = urlparse(url)
    root = f"{parsed.scheme}://{parsed.netloc}"

    if root not in ROBOTS_CACHE:

        robots_url = f"{root}/robots.txt"

        parser = RobotFileParser()
        parser.set_url(robots_url)

        try:
            parser.read()
            ROBOTS_CACHE[root] = parser

        except Exception as exc:

            print(
                f"[ROBOTS ERROR] {robots_url}: {exc}"
            )

            ROBOTS_CACHE[root] = None

    parser = ROBOTS_CACHE[root]

    if parser is None:
        return False

    return parser.can_fetch(
        USER_AGENT,
        url
    )


# ============================================================
# HTTP REQUEST
# ============================================================

def fetch(url):
    """Fetch a public webpage."""

    if not is_allowed(url):

        print(
            f"[SKIPPED - ROBOTS] {url}"
        )

        return None

    try:

        response = session.get(
            url,
            timeout=TIMEOUT_SECONDS
        )

        response.raise_for_status()

        print(
            f"[FETCHED {response.status_code}] {url}"
        )

        return BeautifulSoup(
            response.text,
            "html.parser"
        )

    except requests.RequestException as exc:

        print(
            f"[REQUEST ERROR] {url}: {exc}"
        )

        return None

    finally:

        # Respectful request pacing
        time.sleep(
            REQUEST_DELAY_SECONDS
        )


# ============================================================
# GENERIC PAGE TEXT
# ============================================================

def get_page_lines(soup):
    """
    Return page text as cleaned lines.

    Useful for the structured course summary at the top
    of Birmingham's course pages.
    """

    text = soup.get_text(
        "\n",
        strip=True
    )

    lines = []

    for line in text.splitlines():

        line = clean_text(line)

        if line:
            lines.append(line)

    return lines


# ============================================================
# BIRMINGHAM COURSE SUMMARY
# ============================================================

SUMMARY_LABELS = {
    "Ranking",
    "Campus",
    "Delivery format",
    "Start date",
    "Duration",
    "Award",
    "Entry requirements",
    "Fees (international)",
    "Fees (UK/Ireland)",
}


def extract_summary_field(soup, label):
    """
    Extract a field from Birmingham's top course summary.

    Example:

        Campus
        Dubai

        Delivery format
        In person

        Start date
        September

    We only accept the value immediately following the
    corresponding summary label.
    """

    lines = get_page_lines(soup)

    target_index = None

    for i, line in enumerate(lines):

        if line.lower() == label.lower():

            target_index = i
            break

    if target_index is None:
        return None

    values = []

    for line in lines[target_index + 1:]:

        # Another known summary field means
        # the current field is finished.
        if line in SUMMARY_LABELS:
            break

        # Navigation/content markers should not become data.
        if line in {
            "Ranking details",
            "Full requirements",
            "Fee details",
            "Apply now",
            "Page contents",
        }:
            break

        values.append(line)

        # Summary fields on this site are short.
        if len(values) >= 3:
            break

    return values or None


# ============================================================
# COURSE NAME
# ============================================================

def extract_course_name(soup):

    h1 = soup.find("h1")

    if not h1:
        return None

    return element_text(h1)


# ============================================================
# COURSE LEVEL
# ============================================================

def parse_course_level(award_values):

    if not award_values:
        return None

    text = clean_text(
        " ".join(award_values)
    )

    if not text:
        return None

    lower = text.lower()

    if "master" in lower:
        return "Masters"

    if "bachelor" in lower:
        return "Bachelors"

    if "phd" in lower or "doctor" in lower:
        return "PhD"

    if "foundation" in lower:
        return "Foundation"

    return None


# ============================================================
# DURATION
# ============================================================

def parse_duration(duration_values):

    if not duration_values:
        return None, None

    duration = clean_text(
        " ".join(duration_values)
    )

    if not duration:
        return None, None

    # Primary/full-time duration.
    match = re.search(
        r"(\d+)\s*year",
        duration.lower()
    )

    months = None

    if match:
        months = int(match.group(1)) * 12

    return duration, months


# ============================================================
# ATTENDANCE
# ============================================================

def parse_attendance_type(duration_values):

    if not duration_values:
        return None

    text = clean_text(
        " ".join(duration_values)
    )

    if not text:
        return None

    lower = text.lower()

    if "full-time" in lower:
        return "FULL-TIME"

    if "part-time" in lower:
        return "PART-TIME"

    return None


# ============================================================
# TUITION
# ============================================================

def parse_fee(fee_values):

    if not fee_values:
        return None

    text = clean_text(
        " ".join(fee_values)
    )

    if not text:
        return None

    match = re.search(
        r"\b(AED|GBP|USD|EUR)\s*([\d,]+)",
        text,
        re.IGNORECASE
    )

    if not match:
        return None

    return {
        "currency": match.group(1).upper(),
        "amount": int(
            match.group(2).replace(",", "")
        ),
    }


# ============================================================
# INTAKE PARSER
# ============================================================

def parse_intakes(start_values, fee_values):

    """
    Extract only explicit month/year combinations.

    IMPORTANT:
    We never invent a year.

    Example:
        "September"
            -> None

        "September 2026"
            -> 2026 / September

        "September 2026/January 2027"
            -> both values
    """

    pieces = []

    if start_values:
        pieces.extend(start_values)

    if fee_values:
        pieces.extend(fee_values)

    text = clean_text(
        " ".join(pieces)
    )

    if not text:
        return None

    pattern = re.compile(
        r"(January|February|March|April|May|June|July|"
        r"August|September|October|November|December)"
        r"\s+(20\d{2})",
        re.IGNORECASE
    )

    found = {}

    for match in pattern.finditer(text):

        month = match.group(1).capitalize()
        year = int(match.group(2))

        found.setdefault(
            year,
            []
        )

        if month not in found[year]:
            found[year].append(month)

    if not found:
        return None

    return [
        {
            "year": year,
            "month": months,
        }
        for year, months in sorted(
            found.items()
        )
    ]


# ============================================================
# SECTION FINDER
# ============================================================

def find_heading(soup, heading_text):
    """
    Find an H2/H3 section heading by exact visible text.
    """

    target = heading_text.lower().strip()

    for tag in soup.find_all(["h2", "h3"]):

        text = element_text(tag)

        if (
            text
            and text.lower().strip() == target
        ):
            return tag

    return None


def extract_section_content(
    soup,
    heading_text,
    max_items=10
):
    """
    Extract paragraphs and list items belonging to a section.

    Unlike the previous implementation, this does NOT rely on
    find_next_sibling(). Birmingham nests section content inside
    divs, so we walk forward through the document.

    We stop when another H2/H3 begins.
    """

    heading = find_heading(
        soup,
        heading_text
    )

    if not heading:
        return []

    results = []

    for element in heading.find_all_next():

        # Next major section.
        if (
            element.name in ["h2", "h3"]
            and element is not heading
        ):
            break

        if element.name == "p":

            text = element_text(element)

            if text and text not in results:
                results.append(text)

        elif element.name == "li":

            text = element_text(element)

            if text and text not in results:
                results.append(text)

        if len(results) >= max_items:
            break

    return results


# ============================================================
# COURSE DESCRIPTION
# ============================================================

def extract_course_description(soup):

    content = extract_section_content(
        soup,
        "Course overview",
        max_items=6
    )

    if not content:
        return None

    # Ignore obvious promotional/navigation fragments.
    useful = []

    for item in content:

        lower = item.lower()

        if "sign up for our online prospectus" in lower:
            continue

        if "register your interest" in lower:
            continue

        if item not in useful:
            useful.append(item)

    if not useful:
        return None

    # Waygood asks for 3-6 sentences.
    # We use up to four source paragraphs.
    return clean_text(
        " ".join(useful[:4])
    )


# ============================================================
# CAREER OPPORTUNITIES
# ============================================================

def extract_career_opportunities(soup):

    content = extract_section_content(
        soup,
        "Career opportunities",
        max_items=8
    )

    if not content:
        return None

    useful = []

    for item in content:

        lower = item.lower()

        # Do not include generic careers-network content
        # unless there is no actual career content.
        if (
            "careers network" in lower
            or "careers support" in lower
        ):
            continue

        if item not in useful:
            useful.append(item)

    if not useful:
        return None

    return clean_text(
        " ".join(useful[:4])
    )


# ============================================================
# ENTRY REQUIREMENTS
# ============================================================

def extract_entry_requirements(
    soup,
    summary_values
):
    """
    Use the course summary first.

    This avoids the duplication problem we had when we
    traversed the detailed Entry Requirements section.

    If summary data is unavailable, fall back to the first
    course-specific paragraph from the detailed section.
    """

    if summary_values:

        text = clean_text(
            " ".join(summary_values)
        )

        if text:
            return text

    # Fallback.
    content = extract_section_content(
        soup,
        "Entry requirements",
        max_items=6
    )

    if not content:
        return None

    useful = []

    for item in content:

        lower = item.lower()

        if (
            "to secure your place" in lower
            or "your application will be carefully reviewed" in lower
        ):
            continue

        if "english language requirements" in lower:
            break

        if item not in useful:
            useful.append(item)

    return clean_text(
        " ".join(useful)
    ) if useful else None


# ============================================================
# UNIVERSITY INFORMATION
# ============================================================

def extract_university_info(soup):

    """
    Extract meaningful About-page paragraphs.

    This is intentionally conservative. We do not fabricate
    information that isn't present on the source page.
    """

    paragraphs = []

    for p in soup.find_all("p"):

        text = element_text(p)

        if not text:
            continue

        if len(text) < 70:
            continue

        # Ignore obvious generic/navigation text.
        lower = text.lower()

        if any(
            phrase in lower
            for phrase in [
                "sign up for",
                "register your interest",
                "careers network",
                "learn more",
                "follow us",
            ]
        ):
            continue

        if text not in paragraphs:
            paragraphs.append(text)

    # Keep a small source-based summary.
    if paragraphs:

        return clean_text(
            " ".join(paragraphs[:3])
        )

    return None


# ============================================================
# QS RANKING
# ============================================================

def extract_qs_ranking(soup):

    text = soup.get_text(
        " ",
        strip=True
    )

    patterns = [

        r"(\d+)(?:st|nd|rd|th)?\s+"
        r"QS World Rankings",

        r"(\d+)(?:st|nd|rd|th)?\s+"
        r"in the QS World University Rankings",

        r"QS World University Rankings\s+"
        r"[^0-9]{0,20}(\d+)",
    ]

    for pattern in patterns:

        match = re.search(
            pattern,
            text,
            re.IGNORECASE
        )

        if match:
            return int(
                match.group(1)
            )

    return None


# ============================================================
# ADDRESS
# ============================================================

def extract_address(soup):

    text = soup.get_text(
        "\n",
        strip=True
    )

    if "Dubai International Academic City" in text:
        return "Dubai International Academic City"

    return None


# ============================================================
# IMAGES
# ============================================================

def extract_images(
    soup,
    base_url
):

    logo = None
    banner = None

    # Logo.
    logo_tag = soup.select_one(
        "img[src*='logo']"
    )

    if logo_tag and logo_tag.get("src"):

        logo = absolute_url(
            base_url,
            logo_tag["src"]
        )

    # Banner.
    og_image = soup.select_one(
        "meta[property='og:image']"
    )

    if (
        og_image
        and og_image.get("content")
    ):

        banner = absolute_url(
            base_url,
            og_image["content"]
        )

    return logo, banner


# ============================================================
# UNIVERSITY
# ============================================================

def extract_university(
    homepage_url,
    about_url
):

    record = {

        "universityName":
            "University of Birmingham Dubai",

        "universityType":
            None,

        "universityWebsite":
            homepage_url,

        "universityInfo":
            None,

        "countryName":
            "United Arab Emirates",

        "stateName":
            None,

        "cityName":
            "Dubai",

        "addressLine1":
            None,

        "qsRanking":
            None,

        "theRanking":
            None,

        "usRanking":
            None,

        "courseLevel":
            [],

        "OpenIntakesYears":
            None,

        "OpenIntakesMonths":
            None,

        "TotalEstimatedPerYearText":
            None,

        "applicationFeeWaived":
            None,

        "logoImage":
            None,

        "bannerImage":
            None,

        "sourceUrl":
            about_url,

        "lastVerifiedDate":
            TODAY,
    }

    # --------------------------------------------------------
    # HOMEPAGE
    # --------------------------------------------------------

    home_soup = fetch(
        homepage_url
    )

    if home_soup:

        # Course levels.
        levels = []

        for option in home_soup.select(
            "select option"
        ):

            text = element_text(
                option
            )

            if not text:
                continue

            if text.lower() in {
                "select",
                "study level",
                "select level",
                "please select",
                "all",
            }:
                continue

            if text not in levels:
                levels.append(text)

        record["courseLevel"] = sorted(
            levels
        )

        # Images.
        logo, banner = extract_images(
            home_soup,
            homepage_url
        )

        record["logoImage"] = logo
        record["bannerImage"] = banner

        # IMPORTANT:
        # Birmingham itself publishes the QS ranking
        # on its Dubai homepage.
        record["qsRanking"] = (
            extract_qs_ranking(
                home_soup
            )
        )

    # --------------------------------------------------------
    # ABOUT PAGE
    # --------------------------------------------------------

    about_soup = fetch(
        about_url
    )

    if about_soup:

        record["universityInfo"] = (
            extract_university_info(
                about_soup
            )
        )

        if record["qsRanking"] is None:

            record["qsRanking"] = (
                extract_qs_ranking(
                    about_soup
                )
            )

        record["addressLine1"] = (
            extract_address(
                about_soup
            )
        )

        logo, banner = extract_images(
            about_soup,
            about_url
        )

        if logo:
            record["logoImage"] = logo

        if banner:
            record["bannerImage"] = banner

    return record


# ============================================================
# COURSE
# ============================================================

def extract_course(
    course_url,
    university_name
):

    record = {

        "courseName":
            None,

        "universityName":
            university_name,

        "campusName":
            None,

        "courseLevel":
            None,

        "courseSubDiscipline":
            None,

        "courseTaughtLanguages":
            None,

        "attendanceType":
            None,

        "duration":
            None,

        "durationInMonths":
            None,

        "firstYearTuitionFees":
            None,

        "totalTuitionFee":
            None,

        "applicationFeeWaived":
            None,

        "applicationFeeAmount":
            None,

        "courseURL":
            course_url,

        "internationalApplicationDeadline":
            None,

        "domesticApplicationDeadline":
            None,

        "intakeYears":
            None,

        "entry_requirements":
            None,

        "requiredDocuments":
            None,

        "courseDescription":
            None,

        "careerOpportunities":
            None,

        "acceptanceRate":
            None,

        "sourceUrl":
            course_url,

        "lastVerifiedDate":
            TODAY,
    }

    soup = fetch(
        course_url
    )

    if soup is None:
        return record

    # --------------------------------------------------------
    # COURSE NAME
    # --------------------------------------------------------

    record["courseName"] = (
        extract_course_name(
            soup
        )
    )

    # --------------------------------------------------------
    # CAMPUS
    # --------------------------------------------------------

    campus = extract_summary_field(
        soup,
        "Campus"
    )

    if campus:

        value = clean_text(
            " ".join(campus)
        )

        # Only accept a value actually published
        # by Birmingham's Campus field.
        if value:

            record["campusName"] = value

    # --------------------------------------------------------
    # AWARD / LEVEL
    # --------------------------------------------------------

    award = extract_summary_field(
        soup,
        "Award"
    )

    record["courseLevel"] = (
        parse_course_level(
            award
        )
    )

    # --------------------------------------------------------
    # DURATION
    # --------------------------------------------------------

    duration_values = (
        extract_summary_field(
            soup,
            "Duration"
        )
    )

    (
        record["duration"],
        record["durationInMonths"]
    ) = parse_duration(
        duration_values
    )

    # --------------------------------------------------------
    # ATTENDANCE
    # --------------------------------------------------------

    record["attendanceType"] = (
        parse_attendance_type(
            duration_values
        )
    )

    # --------------------------------------------------------
    # FEES
    # --------------------------------------------------------

    fee_values = (
        extract_summary_field(
            soup,
            "Fees (international)"
        )
    )

    if not fee_values:

        fee_values = (
            extract_summary_field(
                soup,
                "Fees (UK/Ireland)"
            )
        )

    record["firstYearTuitionFees"] = (
        parse_fee(
            fee_values
        )
    )

    # --------------------------------------------------------
    # INTAKES
    # --------------------------------------------------------

    start_values = (
        extract_summary_field(
            soup,
            "Start date"
        )
    )

    # We only create year/month objects when an
    # explicit year is present in the source.
    record["intakeYears"] = (
        parse_intakes(
            start_values,
            fee_values
        )
    )

    # --------------------------------------------------------
    # ENTRY REQUIREMENTS
    # --------------------------------------------------------

    entry_values = (
        extract_summary_field(
            soup,
            "Entry requirements"
        )
    )

    record["entry_requirements"] = (
        extract_entry_requirements(
            soup,
            entry_values
        )
    )

    # --------------------------------------------------------
    # COURSE DESCRIPTION
    # --------------------------------------------------------

    record["courseDescription"] = (
        extract_course_description(
            soup
        )
    )

    # --------------------------------------------------------
    # CAREER OPPORTUNITIES
    # --------------------------------------------------------

    record["careerOpportunities"] = (
        extract_career_opportunities(
            soup
        )
    )

    return record


# ============================================================
# VALIDATION
# ============================================================

def validate_university(record):

    required = [
        "universityName",
        "universityWebsite",
        "sourceUrl",
        "lastVerifiedDate",
    ]

    for field in required:

        if not record.get(field):

            raise ValueError(
                f"University missing: {field}"
            )

    if not isinstance(
        record["courseLevel"],
        list
    ):

        raise ValueError(
            "University courseLevel "
            "must be a list"
        )


def validate_course(record):

    required = [
        "courseName",
        "universityName",
        "courseURL",
        "sourceUrl",
        "lastVerifiedDate",
    ]

    for field in required:

        if not record.get(field):

            raise ValueError(
                f"Course missing: {field}"
            )

    allowed_attendance = {
        "FULL-TIME",
        "PART-TIME",
        "PART-TIME-ONLINE",
        "ONLINE",
        "MIXED",
        None,
    }

    if record["attendanceType"] not in (
        allowed_attendance
    ):

        raise ValueError(
            f"Invalid attendance type: "
            f"{record['attendanceType']}"
        )

    if record["universityName"] != (
        "University of Birmingham Dubai"
    ):

        raise ValueError(
            "University name mismatch"
        )


# ============================================================
# MAIN
# ============================================================

def main():

    homepage_url = (
        "https://www.birmingham.ac.uk/dubai"
    )

    about_url = (
        "https://www.birmingham.ac.uk/dubai/about"
    )

    course_urls = [

        "https://www.birmingham.ac.uk/dubai/study/postgraduate/subjects/engineering-courses/advanced-engineering-management-msc",

        "https://www.birmingham.ac.uk/dubai/study/postgraduate/subjects/engineering-courses/construction-management-msc",

        "https://www.birmingham.ac.uk/dubai/study/postgraduate/subjects/computer-science-courses/artificial-intelligence-and-machine-learning-msc",
    ]

    print("=" * 70)
    print("WAYGOOD DATA EXTRACTION ASSIGNMENT")
    print("University of Birmingham Dubai")
    print("=" * 70)

    # --------------------------------------------------------
    # UNIVERSITY
    # --------------------------------------------------------

    print("\n[1/2] Scraping university...")

    university = extract_university(
        homepage_url,
        about_url
    )

    validate_university(
        university
    )

    # --------------------------------------------------------
    # COURSES
    # --------------------------------------------------------

    print("\n[2/2] Scraping courses...")

    courses = []

    for index, url in enumerate(
        course_urls,
        start=1
    ):

        print(
            f"\nCourse {index}/{len(course_urls)}"
        )

        course = extract_course(
            url,
            university[
                "universityName"
            ]
        )

        validate_course(
            course
        )

        courses.append(
            course
        )

    # --------------------------------------------------------
    # WRITE UNIVERSITY JSON
    # --------------------------------------------------------

    with open(
        "university.json",
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            university,
            file,
            indent=2,
            ensure_ascii=False
        )

    # --------------------------------------------------------
    # WRITE COURSES JSON
    # --------------------------------------------------------

    with open(
        "courses.json",
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            courses,
            file,
            indent=2,
            ensure_ascii=False
        )

    # --------------------------------------------------------
    # SUMMARY
    # --------------------------------------------------------

    print("\n" + "=" * 70)
    print("SCRAPING COMPLETE")
    print("=" * 70)

    print(
        f"University : "
        f"{university['universityName']}"
    )

    print(
        f"QS Ranking : "
        f"{university['qsRanking']}"
    )

    print(
        f"Courses    : "
        f"{len(courses)}"
    )

    for course in courses:

        print(
            f"\n  {course['courseName']}"
        )

        print(
            f"    Campus: "
            f"{course['campusName']}"
        )

        print(
            f"    Level: "
            f"{course['courseLevel']}"
        )

        print(
            f"    Fee: "
            f"{course['firstYearTuitionFees']}"
        )

        print(
            f"    Description: "
            f"{'YES' if course['courseDescription'] else 'NULL'}"
        )

        print(
            f"    Career: "
            f"{'YES' if course['careerOpportunities'] else 'NULL'}"
        )

    print("\nCreated:")
    print("  university.json")
    print("  courses.json")
    print("=" * 70)


if __name__ == "__main__":
    main()