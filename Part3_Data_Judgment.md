# Part 3 — Data Judgment

## 1. One field I couldn't reliably find

I could not reliably populate fields such as `applicationFeeAmount` and `applicationFeeWaived` from the course pages. I checked the course summary, application process section, fee section and available admissions information. Because the pages did not explicitly state that an application fee was either required or waived, I kept both fields as `null` rather than assuming that no fee meant a waived fee.

## 2. Handling different fee values

The course pages showed different tuition amounts for full-time and part-time study. For example, Advanced Engineering Management lists AED 155,483 per year for full-time and AED 77,742 per year for part-time. I did not treat these as conflicting values because they correspond to different attendance types. I stored the full-time amount in `firstYearTuitionFees` and preserved the published distinction rather than combining or averaging the figures.

## 3. No application fee vs. not mentioned

I would only set `applicationFeeWaived` to `true` if the university explicitly stated that the application fee was waived or that there was no application fee. If the page simply does not mention an application fee after checking the relevant admissions and application sections, I would use `null`. This prevents an absence of information from being interpreted as a confirmed zero-cost application.
