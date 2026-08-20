# Waygood — AI/ML Data Extraction Intern Assignment

## University of Birmingham Dubai

This project extracts publicly available university and course information from the official University of Birmingham Dubai website and converts it into the JSON schema provided in the Waygood take-home assignment.

### Courses

1. Advanced Engineering Management (Dubai) MSc
2. Construction Management (Dubai) MSc
3. Artificial Intelligence (AI) and Machine Learning (Dubai) MSc

## Files

- `university.json` — one university record
- `courses.json` — three course records
- `Part3_Data_Judgment.md` — required data-judgment answers
- `Part4_Approach_Note.md` — bonus approach note
- `README.md` — project documentation
- `Scrape university courses.py` — scraper file

## Technologies

- Python 3
- Requests
- BeautifulSoup4
- Regular Expressions
- JSON
- `urllib.robotparser`

## Scraping Approach

1. Check `robots.txt` before requesting a page.
2. Request only publicly accessible pages.
3. Use a descriptive User-Agent.
4. Wait between requests to avoid aggressive request rates.
5. Parse HTML using BeautifulSoup.
6. Extract course metadata from labelled course-summary fields.
7. Extract course overview and career sections.
8. Normalize fees into ISO currency codes and numeric amounts.
9. Convert explicitly published duration information into months.
10. Preserve `null` when information is not explicitly available.
11. Validate required fields before writing JSON.

## Null Handling

The central data-quality rule is:

> Missing information is represented as `null` rather than guessed.

For example, if a course page does not explicitly state an application fee, the scraper does not assume that the application is free.

Similarly, missing acceptance rates, deadlines, required documents or teaching languages are not filled using information from another course.

## Data Normalization

Published:

`AED 174,509`

Stored as:

```json
{
  "currency": "AED",
  "amount": 174509
}
```

Published:

`1 year full-time, 2 years part-time`

Stored with the published text plus:

`durationInMonths: 12`

The month conversion represents the primary/full-time duration.

## Source Hygiene

All extracted information comes from official University of Birmingham pages. The scraper does not attempt to bypass login pages, CAPTCHAs, paywalls or other security controls.

The scraper checks `robots.txt` and uses request pacing.

## Source URLs

University:
https://www.birmingham.ac.uk/dubai/about

Course pages:

- https://www.birmingham.ac.uk/dubai/study/postgraduate/subjects/engineering-courses/advanced-engineering-management-msc
- https://www.birmingham.ac.uk/dubai/study/postgraduate/subjects/engineering-courses/construction-management-msc
- https://www.birmingham.ac.uk/dubai/study/postgraduate/subjects/computer-science-courses/artificial-intelligence-and-machine-learning-msc

## Limitations

This scraper is designed for the assigned University of Birmingham Dubai pages rather than as a universal crawler.

Potential limitations include website layout changes, JavaScript-rendered content, changed fee presentation, changed headings, PDF-only information and dynamic content.

For a production ingestion pipeline, failed or low-confidence records should be routed to a review queue rather than silently accepted.

## Data Quality Philosophy

The priority order is:

1. Accuracy
2. Source traceability
3. Null discipline
4. Schema consistency
5. Respectful scraping

The guiding principle is:

> If the source does not state it clearly, do not invent it.
