import os
import re
import csv
import base64
import time
from datetime import datetime
from urllib.parse import urljoin
from rapidocr_onnxruntime import RapidOCR
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select, WebDriverWait

# --- Configuration & Setup ---
SEARCH_URL = "https://ohtrafficdata.dps.ohio.gov/crashRetrieval"
DOWNLOAD_FOLDER = os.path.abspath("Crash_Reports")
os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)

# Initialize RapidOCR once outside the loop
ocr = RapidOCR()

# Initialize Chrome WebDriver
driver = webdriver.Chrome()
driver.set_script_timeout(60)  # Timeout for async JavaScript fetch
driver.get(SEARCH_URL)

# JavaScript snippet to fetch PDFs directly inside the browser without opening new tabs
FETCH_JS = """
var callback = arguments[arguments.length - 1];
var actionUrl = arguments[0];
var token = arguments[1];
var reportId = arguments[2];

var formData = new URLSearchParams();
formData.append('__RequestVerificationToken', token);
formData.append('id', reportId);

fetch(actionUrl, {
    method: 'POST',
    body: formData,
    credentials: 'include'
})
.then(response => {
    if (!response.ok) throw new Error('HTTP ' + response.status);
    return response.blob();
})
.then(blob => {
    var reader = new FileReader();
    reader.onloadend = function() {
        callback({success: true, data: reader.result});
    };
    reader.readAsDataURL(blob);
})
.catch(err => {
    callback({success: false, error: err.toString()});
});
"""

today = datetime.now().strftime("%m/%d/%Y")
today_file_str = datetime.now().strftime("%Y-%m-%d")

# List to store summary data for the final report
report_summary = []

# Get the total number of counties from the dropdown
dropdown = Select(driver.find_element(By.ID, 'ddlCounties'))
total_counties = len(dropdown.options)

# --- Main Loop: Iterate Through All Counties ---
for i in range(1, total_counties):
    # Wait until the county dropdown is available on the search page
    WebDriverWait(driver, 15).until(
        lambda d: len(d.find_elements(By.ID, 'ddlCounties')) > 0
    )

    # Fill in Start Date and End Date
    start_date_input = driver.find_element(By.ID, 'txtCrashStartDate')
    start_date_input.clear()
    start_date_input.send_keys(today)

    end_date_input = driver.find_element(By.ID, 'txtCrashEndDate')
    end_date_input.clear()
    end_date_input.send_keys(today)

    # Re-locate dropdown inside the loop to avoid StaleElementReferenceException
    dropdown = Select(driver.find_element(By.ID, 'ddlCounties'))
    county_name = dropdown.options[i].text
    dropdown.select_by_index(i)
    print(f"\n[{i}/{total_counties - 1}] Selected: {county_name}")

    # Track county status for the final report
    county_status = "Unknown"
    reports_found = 0
    downloaded_count = 0
    failed_count = 0
    downloaded_files = []

    # --- Captcha Solving & Search Loop ---
    results_loaded = False
    while True:
        # 1. Extract and decode the Base64 captcha image
        captcha_img = driver.find_element(By.CLASS_NAME, 'captchaImage')
        img_src = captcha_img.get_attribute('src')
        base64_data = img_src.split(',')[1].strip()
        image_bytes = base64.b64decode(base64_data)

        # 2. Read text using RapidOCR and keep only alphanumeric characters
        result, _ = ocr(image_bytes)
        raw_text = "".join([line[1] for line in result]) if result else ""
        captcha_text = re.sub(r'[^a-zA-Z0-9]', '', raw_text)
        print("Detected Captcha:", captcha_text)

        # 3. Refresh captcha if the cleaned text is not strictly 6 characters
        if len(captcha_text) != 6:
            print(f"Expected 6 characters, got {len(captcha_text)}. Refreshing Captcha...")
            driver.find_element(By.CSS_SELECTOR, 'a.btn-captcha').click()
            time.sleep(1.5)
            continue

        # 4. Enter captcha and verify all 6 characters were actually typed
        captcha_input = driver.find_element(By.ID, 'txtCaptcha')
        captcha_input.clear()
        captcha_input.send_keys(captcha_text)

        if captcha_input.get_attribute('value') != captcha_text:
            driver.execute_script("arguments[0].value = arguments[1];", captcha_input, captcha_text)

        search_btn = driver.find_element(By.ID, 'btnSearch')
        driver.execute_script("arguments[0].click();", search_btn)

        # 5. Wait for results table, "No Results" message, or a validation error (max 15s)
        try:
            WebDriverWait(driver, 15).until(
                lambda d: len(d.find_elements(By.ID, 'mySearchTable')) > 0 or
                          len(d.find_elements(By.CSS_SELECTOR, 'div[aria-label="No Results Message"]')) > 0 or
                          any(el.text.strip() != "" for el in d.find_elements(By.CSS_SELECTOR, 'span.field-validation-error'))
            )
        except Exception:
            print("Timed out waiting for page load. Rechecking...")

        # 6. Check if "No results found" message appeared -> move to next county
        no_results = driver.find_elements(By.CSS_SELECTOR, 'div[aria-label="No Results Message"]')
        if no_results and "no results found" in no_results[0].text.lower():
            print(f"No results found for {county_name}. Moving to next county...")
            county_status = "No Results"
            break

        # 7. Check if the results table loaded
        if len(driver.find_elements(By.ID, 'mySearchTable')) > 0:
            print("Success! Search results page loaded.")
            results_loaded = True
            break

        # 8. Check for validation errors on the page
        all_errors = [
            el.text.strip()
            for el in driver.find_elements(By.CSS_SELECTOR, 'span.field-validation-error')
            if el.text.strip() != ""
        ]
        if all_errors:
            print("Page Errors:", all_errors)
            if any("CAPTCHA" in err.upper() for err in all_errors):
                time.sleep(1)
                continue
            else:
                print("Validation error in a non-captcha field. Skipping this county.")
                county_status = f"Error: {', '.join(all_errors)}"
                break

    # --- Download PDF Reports ---
    if results_loaded:
        forms = driver.find_elements(By.CSS_SELECTOR, '#mySearchTable tbody form')
        reports_found = len(forms)
        print(f"Total {reports_found} report(s) found for {county_name}.")

        for index, form in enumerate(forms, start=1):
            try:
                action_url = urljoin(driver.current_url, form.get_attribute('action'))
                token = form.find_element(By.NAME, '__RequestVerificationToken').get_attribute('value')
                report_id = form.find_element(By.NAME, 'id').get_attribute('value')

                # Extract Crash Number from the row to use as the filename
                row = form.find_element(By.XPATH, './ancestor::tr')
                crash_number = row.find_elements(By.TAG_NAME, 'td')[1].text.strip().replace("/", "-")

                # Fetch PDF inside Chrome without opening a new tab
                result = driver.execute_async_script(FETCH_JS, action_url, token, report_id)

                if result and result.get('success'):
                    base64_pdf = result['data'].split(',')[1]
                    pdf_bytes = base64.b64decode(base64_pdf)

                    if b'%PDF' in pdf_bytes[:10]:
                        file_name = f"{crash_number}.pdf"
                        file_path = os.path.join(DOWNLOAD_FOLDER, file_name)
                        with open(file_path, 'wb') as f:
                            f.write(pdf_bytes)
                        downloaded_count += 1
                        downloaded_files.append(file_name)
                        print(f"[{index}/{reports_found}] Downloaded: {file_name}")
                    else:
                        failed_count += 1
                        print(f"[{index}/{reports_found}] Valid PDF not received for {crash_number}.")
                else:
                    failed_count += 1
                    print(f"[{index}/{reports_found}] Failed for {crash_number}: {result.get('error')}")

            except Exception as e:
                failed_count += 1
                print(f"[{index}/{reports_found}] Error: {e}")

        county_status = "Downloaded" if downloaded_count > 0 else "Download Failed"
        print(f"Finished downloading reports for {county_name}.")
        time.sleep(2)

    # Record this county's result in the summary list
    report_summary.append({
        "Date": today,
        "County": county_name,
        "Status": county_status,
        "Reports Found": reports_found,
        "Downloaded": downloaded_count,
        "Failed": failed_count,
        "Downloaded Files": ", ".join(downloaded_files) if downloaded_files else "None"
    })

    # Return to the search page for the next county
    driver.get(SEARCH_URL)

# --- Generate Final Summary Report (CSV + Console) ---
csv_report_path = os.path.join(DOWNLOAD_FOLDER, f"Summary_Report_{today_file_str}.csv")
with open(csv_report_path, mode='w', newline='', encoding='utf-8') as csv_file:
    fieldnames = ["Date", "County", "Status", "Reports Found", "Downloaded", "Failed", "Downloaded Files"]
    writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(report_summary)

# Print clean summary in the console
counties_with_pdfs = [r for r in report_summary if r["Downloaded"] > 0]
counties_no_results = [r for r in report_summary if r["Status"] == "No Results"]
total_pdfs = sum(r["Downloaded"] for r in report_summary)

print("\n" + "=" * 60)
print(f"FINAL CRASH REPORT SUMMARY ({today})")
print("=" * 60)
print(f"Total Counties Processed : {len(report_summary)}")
print(f"Counties With PDFs       : {len(counties_with_pdfs)}")
print(f"Counties With No Results : {len(counties_no_results)}")
print(f"Total PDFs Downloaded    : {total_pdfs}")
print("-" * 60)

if counties_with_pdfs:
    print("Counties with Downloaded PDFs:")
    for r in counties_with_pdfs:
        print(f"  - {r['County']}: {r['Downloaded']} PDF(s) ({r['Downloaded Files']})")
else:
    print("No PDFs were downloaded for any county today.")

print("-" * 60)
print(f"Full CSV report saved to: {csv_report_path}")
print("=" * 60)
