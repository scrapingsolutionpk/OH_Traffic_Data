# Ohio Traffic Data Crash Report Scraper

An automated Python scraper using **Selenium** and **RapidOCR** to retrieve daily traffic crash reports (PDFs) across all Ohio counties from the [Ohio Department of Public Safety Crash Retrieval Portal](https://ohtrafficdata.dps.ohio.gov/crashRetrieval).

## Features

- **Automated County Iteration:** Loops through every county in the portal's dropdown list for the current date.
- **Built-in Captcha Solving:** Extracts Base64 captcha images and solves them automatically using `RapidOCR`, refreshing until a valid 6-character alphanumeric string is detected.
- **In-Browser PDF Fetching:** Uses an asynchronous JavaScript `fetch()` request inside the active Chrome session (preserving cookies and `__RequestVerificationToken`) to download PDFs directly without opening new tabs.
- **PDF Validation:** Verifies downloaded files contain valid `%PDF` headers before saving them using their crash number as the filename.
- **Summary Reporting:** Generates a daily CSV report (`Summary_Report_YYYY-MM-DD.csv`) and prints a clean breakdown of processed counties, found reports, and downloads in the console.

## Prerequisites

- **Python 3.8+**
- **Google Chrome** installed on your machine (Selenium 4+ automatically manages ChromeDriver).

## Installation

1. **Clone the repository:**
   ```bash
   git clone https://github.com/scrapingsolutionpk/OH_Traffic_Data
