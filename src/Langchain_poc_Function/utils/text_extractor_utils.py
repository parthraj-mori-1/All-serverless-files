import re
import boto3
from io import BytesIO
import pandas as pd

s3_client = boto3.client("s3")

excel_page = s3_client.get_object(Bucket='landmark-policy-data', Key='Page Required.xlsx')
excel_page_tf = BytesIO(excel_page['Body'].read())
df_tf_page = pd.read_excel(excel_page_tf, sheet_name='Sheet1').fillna("")
df_tf_page['company'] = df_tf_page['In Comp'].str.strip().str.upper()

def detect_company_from_text(pdf_text, df_tf_page):
    text = pdf_text.upper()
    counts = {}

    for company in df_tf_page["company"].unique():
        if not company:
            continue

        pattern = r"\b" + re.escape(company) + r"\b"
        counts[company] = len(re.findall(pattern, text))

    if not counts:
        return None, None

    detected_company = max(counts, key=counts.get)

    if counts[detected_company] == 0:
        return None, None

    total_pages = int(
        df_tf_page.loc[df_tf_page["company"] == detected_company, "Total page policy"].iloc[0]
    )

    return detected_company, total_pages


def detect_company_name(pdf_document, df_tf_page, max_pages=2):
    header_texts = []

    for page_num in range(min(max_pages, pdf_document.page_count)):
        page = pdf_document[page_num]
        blocks = page.get_text("dict")["blocks"]

        for b in blocks:
            if b["type"] != 0:
                continue
            for line in b["lines"]:
                for span in line["spans"]:
                    if span["size"] >= 12 and span["bbox"][1] < 150:
                        header_texts.append(span["text"])

    header_blob = " ".join(header_texts).upper()

    for company in df_tf_page["company"].unique():
        pattern = r"\b" + re.escape(company) + r"\b"
        if re.search(pattern, header_blob):
            total_pages = int(
                df_tf_page.loc[df_tf_page["company"] == company, "Total page policy"].iloc[0]
            )
            return company, total_pages

    return None, None

def parse_page_required(page_required, pdf_page_count):
    if not page_required or not isinstance(page_required, str):
        return list(range(pdf_page_count))

    match = re.search(r'(\d+)\s*to\s*(\d+)', page_required.lower())
    if not match:
        return list(range(pdf_page_count))

    start = max(int(match.group(1)) - 1, 0)
    end = min(int(match.group(2)), pdf_page_count)

    return list(range(start, end))

def decide_pages_to_read(
    pdf_document,
    detected_company,
    excel_total_pages,
    df_tf_page
):
    pdf_page_count = pdf_document.page_count

    # No company detected → full PDF
    if not detected_company or not excel_total_pages:
        return list(range(pdf_page_count)), None

    # Page count mismatch → full PDF
    if pdf_page_count != excel_total_pages:
        return list(range(pdf_page_count)), None

    # Page count matches → use Page Required
    row = df_tf_page[df_tf_page["company"] == detected_company].iloc[0]
    page_required = row.get("Page Required")

    page_indexes = parse_page_required(page_required, pdf_page_count)
    return page_indexes, page_required
