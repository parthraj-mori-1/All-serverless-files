import re
import boto3
import io
from io import BytesIO
import pandas as pd
import fitz

s3_client = boto3.client("s3")

excel_page = s3_client.get_object(Bucket='landmark-policy-data', Key='Page Required.xlsx')
excel_page_tf = BytesIO(excel_page['Body'].read())
df_tf_page = pd.read_excel(excel_page_tf, sheet_name='Sheet2').fillna("")
df_tf_page['companyname'] = df_tf_page['name'].str.strip().str.upper()
df_tf_page['company'] = df_tf_page['In Comp'].str.strip().str.upper()

def detect_company_from_text(pdf_text, df_tf_page):
    text = pdf_text.upper()
    counts = {}

    for company in df_tf_page["companyname"].unique():
        if not company:
            continue

        pattern = r"\b" + re.escape(company) + r"\b"
        counts[company] = len(re.findall(pattern, text))

    if not counts:
        return None, None

    detected_company = max(counts, key=counts.get)

    if counts[detected_company] == 0:
        return None, None
    
    # Find the row where companyname matches the detected company
    matching_row = df_tf_page[df_tf_page["companyname"] == detected_company]
    
    if matching_row.empty:
        return None, None
    
    # Get the corresponding "In Comp" value and the "Detail on page" value
    company_in_comp = matching_row["company"].iloc[0]  # This is the "In Comp" column
    raw_pages = matching_row["Detail on page"].iloc[0]

    # convert "1,2,3" → [1, 2, 3]
    pages_required = [
        int(p.strip())
        for p in str(raw_pages).split(",")
        if p.strip().isdigit()
    ]

    return company_in_comp, pages_required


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

    for company in df_tf_page["companyname"].unique():
        pattern = r"\b" + re.escape(company) + r"\b"
        if re.search(pattern, header_blob):
            raw_pages = df_tf_page.loc[
                df_tf_page["companyname"] == company, "Detail on page"].iloc[0]

            # convert "1,2,3" → [1, 2, 3]
            pages_required = [
                int(p.strip())
                for p in str(raw_pages).split(",")
                if p.strip().isdigit()
            ]

            return company, pages_required

    return None, None

def parse_pages(pages_required):
    """
    Converts page strings like:
    '1,2,3' → [1,2,3]
    '1-3' → [1,2,3]
    '1,3-5' → [1,3,4,5]
    """
    if not pages_required:
        return []

    pages_required = str(pages_required)
    pages = set()

    for part in pages_required.split(","):
        part = part.strip()
        if "-" in part:
            start, end = part.split("-")
            pages.update(range(int(start), int(end) + 1))
        else:
            pages.add(int(part))

    return sorted(pages)

def get_valid_pages(page_numbers, pdf_document):
    max_pages = pdf_document.page_count
    return [
        p for p in page_numbers
        if isinstance(p, int) and 1 <= p <= max_pages
    ]


def extract_text_from_pages(pdf_document, page_numbers):
    """
    page_numbers → [1,2,3] (1-based)
    """
    extracted_text = []

    for p in page_numbers:
        page_index = p - 1  # PyMuPDF is 0-based
        if page_index < 0 or page_index >= pdf_document.page_count:
            continue

        page = pdf_document[page_index]
        extracted_text.append(page.get_text())

    return "\n".join(extracted_text)

# def normalize_pdf_text(pdf_text):
#     """
#     Remove character-level spacing like 'P o l i c y' -> 'Policy'
#     Preserves intentional multi-space gaps for columns
#     """
#     lines = pdf_text.split('\n')
#     normalized_lines = []
    
#     for line in lines:
#         # Only fix spaced-out words where EVERY character has exactly 1 space after it
#         # Pattern: word boundary, char, space, char, space, char... (at least 3 chars)
        
#         # Find and replace spaced-out sequences
#         # Example: "P o l i c y" -> "Policy"
#         def remove_char_spacing(match):
#             # Remove all spaces from the matched spaced-out word
#             return match.group(0).replace(' ', '')
        
#         # Pattern: at least 3 single characters with single spaces between them
#         # \b(\w\s){2,}\w\b matches patterns like "P o l i c y"
#         normalized = re.sub(r'\b(\w\s){2,}\w\b', remove_char_spacing, line)
        
#         # DON'T collapse all spaces - keep the original spacing for columns
        
#         normalized_lines.append(normalized.strip())
    
#     return '\n'.join(normalized_lines)


# def get_city_context(pdf_text, company):
#     """Find matching keyword and return 2 lines before + 2 lines after"""

#     keyword_map = {
#         "manipal": "policy servicing office",
#         "iffco": "policy servicing office",
#         "aditya": "policy issuing office",
#         "bajaj": "policy issuing office",
#         "care": "place of issue",
#         "hdfc": "policy issuing office",
#         "icici": "servicing branch name",
#         "liberty": "policy servicing office",
#         "niva": "servicing branch details",
#         "reliance": "policy issuing branch & address",
#         "star": "issuing office address",
#         "royal":"gst invoice"
#     }

#     lines = pdf_text.split('\n')
#     company_key = company.lower().strip() if company else None

#     keyword = keyword_map.get(company_key)
#     print(f"[INFO] Company: {company_key}, Keyword: {keyword}")

#     if not keyword:
#         return None

#     keyword = keyword.lower()

#     # Multi-line search
#     for i in range(len(lines) - 1):
#         combined = (lines[i] + ' ' + lines[i + 1]).lower()
#         combined = re.sub(r'\s+', ' ', combined).strip()

#         if keyword in combined:
#             start = max(0, i - 1)
#             end = min(len(lines), i + 7)
#             return '\n'.join(lines[start:end])

#     # Single-line fallback
#     for i, line in enumerate(lines):
#         normalized_line = re.sub(r'\s+', ' ', line.lower()).strip()
#         if keyword in normalized_line:
#             start = max(0, i - 1)
#             end = min(len(lines), i + 7)
#             return '\n'.join(lines[start:end])

#     return None



def extract_text_without_footer(pdf_document, page_numbers, footer_margin=100):
    """
    Extract text from specified pages while excluding ONLY footers.
    Uses PyMuPDF's optimized reading order.
    
    Parameters:
    -----------
    pdf_document : fitz.Document
        The PDF document object
    page_numbers : list
        List of page numbers to extract (1-based indexing)
    footer_margin : int
        Pixels from bottom to exclude as footer (default: 100)
        
    Returns:
    --------
    str : Extracted text with footer removed in reading order
    """
    extracted_texts = []

    for page_num in page_numbers:
        page_index = page_num - 1

        if page_index < 0 or page_index >= pdf_document.page_count:
            continue

        page = pdf_document[page_index]
        page_height = page.rect.height
        content_bottom = page_height - footer_margin

        # Define clip rectangle (exclude footer)
        clip_rect = fitz.Rect(0, 0, page.rect.width, content_bottom)

        # Extract text in reading order from the clipped area
        text = page.get_text("text", sort=True, clip=clip_rect)

        if text.strip():
            extracted_texts.append(text.strip())

    return "\n\n".join(extracted_texts)







