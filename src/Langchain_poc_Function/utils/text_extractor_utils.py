import re
import boto3
import io
from io import BytesIO
import pandas as pd
# import pdfplumber
# from tempfile import NamedTemporaryFile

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
    raw_pages = df_tf_page.loc[
        df_tf_page["company"] == detected_company, "Detail on page"].iloc[0]

    # convert "1,2,3" → [1, 2, 3]
    pages_required = [
        int(p.strip())
        for p in str(raw_pages).split(",")
        if p.strip().isdigit()
    ]

    return detected_company, pages_required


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
            raw_pages = df_tf_page.loc[
                df_tf_page["company"] == company, "Detail on page"].iloc[0]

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




def get_city_context(pdf_text):
    """Find first matching keyword and return 2 lines before + 2 lines after"""
    keywords = [
        'policy servicing branch',
        'issuing office name & address',
        'policy issuing branch',
        'policy issuing office',
        'policy servicing office',
        'servicing branch',
        'gstin address'
    ]
    
    lines = pdf_text.split('\n')
    
    for keyword in keywords:
        # Try multi-line matching first
        for i in range(len(lines) - 1):
            combined = (lines[i] + ' ' + lines[i+1]).lower()
            # NORMALIZE: Remove extra spaces between characters
            combined = re.sub(r'\s+', ' ', combined).strip()
            
            if keyword in combined:
                start = max(0, i - 2)
                end = min(len(lines), i + 4)
                context_lines = lines[start:end]
                return '\n'.join(context_lines)
        
        # Fallback: single line search with normalization
        for i, line in enumerate(lines):
            normalized_line = re.sub(r'\s+', ' ', line.lower()).strip()
            if keyword in normalized_line:
                start = max(0, i - 2)
                end = min(len(lines), i + 3)
                context_lines = lines[start:end]
                return '\n'.join(context_lines)
    
    return None

TP_KEYWORD_MAP = {
    "reliance": [
        "basic liability"
    ],
    "tata": [
        "basic tp premimum",
        "b. liability",
        "trailer tp",

    ],
    "go digit": [
        "basic third-party liability ",
        "basic third-party liability",
        "third party liability premium",
        "third party basic"
    ],
    "oriental": [
        "basic tp cover"
    ],
    "shriram": [
        "basic tp cover"
    ],
    "national": [
        "legal liability cover",
        "basic tp premium",
        "basic prem.",
    ],
    "bajaj":[
        "basic third party liability"
    ],
    "sbi":[
        "third party basic premium",
        "third party premium",
        "basic third-party liability premium",
        "third party bodily injury",
        "basic tp",
    ],
    "generali central":[
        "basic premium including premium for tppd",
        "b-liability"
    ],
    "icici":[
        "basic third party liability"
    ],
    "united": [
        "b. basic - tp",
        "b. basic tp",
        "trailer tp"
    ],
        "default": [
        "basic third party liability",
        "third party liability",
        "basic tp premium",
        "b-liability",
        "basic - tp",
        "premium for tppd",
        "basic liability (tppd 1)",
        "liability - section ii",
        "section ii - liability"
        "basic tp",
        "third party premium"
    ]
    

}

def get_third_party_context(pdf_text, company_name):
    """
    Extract context windows for Basic Third Party / Act Liability premiums
    using company-specific keyword mapping.
    Negative keywords are REMOVED, not rejected.
    """

    print("---- TP CONTEXT EXTRACTION START ----")

    company_key = company_name.lower().strip() if company_name else "default"
    print(f"[INFO] Company key resolved as: {company_key}")

    positive_keywords = TP_KEYWORD_MAP.get(
    company_key,
    TP_KEYWORD_MAP["default"]
    )
    print(f"[INFO] Positive keywords used: {positive_keywords}")

    negative_keywords = [
        "rounded",
        "net premium",
        "gross premium",
        "total tp premium",
        "total act premium",
        "total basic premimum",
        "total basic liability premium"
    ]
    #print(f"[INFO] Negative keywords used (to be removed): {negative_keywords}")

    lines = pdf_text.split('\n')
    collected_contexts = []

    def clean_negative_keywords(text):
        """
        If a line contains any negative keyword, discard the entire line.
        """
        lowered = text.lower()
        for nk in negative_keywords:
            if nk in lowered:
                return ""   # ❌ drop the whole line
        return text.strip()


    for i, line in enumerate(lines):
        normalized_line = re.sub(r'\s+', ' ', line.lower()).strip()

        matched_keywords = [pk for pk in positive_keywords if pk in normalized_line]
        if matched_keywords:
            #print(f"\n[MATCH] Line {i}: {line.strip()}")
            print(f"        Matched keywords: {matched_keywords}")

            start = max(0, i - 1)
            
            # Keywords that indicate need for extended context
            extended_keywords = ['tp breakup', 'breakup', 'year-wise', 'year 1', 'year 2', 'year 3']
            
            # Check if any extended keyword is present
            needs_extended_context = any(keyword in normalized_line for keyword in extended_keywords)
            
            if needs_extended_context:
                # Take 6 lines after the matched line
                end = min(len(lines), i + 7)  # current + 6 more
                print(f"        [EXTENDED CONTEXT] Taking {end - start} lines (keyword: {[k for k in extended_keywords if k in normalized_line]})")
            else:
                # Default: take only 1 line after
                end = min(len(lines), i + 3)  # current + 1 more
            
            window = lines[start:end]

            # cleaned_window = []
            # for wline in window:
            #     cleaned_line = clean_negative_keywords(wline)
            #     if cleaned_line != wline:
            #         print(f"        🧹 Cleaned line:")
            #         print(f"            BEFORE: {wline.strip()}")
            #         print(f"            AFTER : {cleaned_line}")
            #     cleaned_window.append(cleaned_line)

            context_block = '\n'.join(window)
            collected_contexts.append(context_block)

    unique_contexts = list(dict.fromkeys(collected_contexts))
    print(f"\n[SUMMARY] Context blocks found: {len(unique_contexts)}")
    print("---- TP CONTEXT EXTRACTION END ----")

    return '\n\n'.join(unique_contexts) if unique_contexts else None


def extract_amounts_from_context(tp_context):
    """
    Extract all numeric amounts from TP context text
    """
    if not tp_context:
        return []

    amounts = re.findall(r"[₹]?\s*([\d,]+(?:\.\d{1,2})?)", tp_context)
    cleaned = []
    for amt in amounts:
        try:
            cleaned.append(float(amt.replace(",", "")))
        except:
            pass
    return list(set(cleaned))



# def clean_pdf_text_for_tp(pdf_text):
#     """Remove confusing terms that might mislead TP extraction"""
    
#     # Terms to remove (case-insensitive)
#     removal_patterns = [
#         r'total\s+tp\s+premium',
#         r'total\s+third\s+party\s+premium',
#         r'total\s+third\s+party',
#         r'total\s+tp'
#     ]
    
#     cleaned_text = pdf_text
    
#     for pattern in removal_patterns:
#         # Replace with empty string, case-insensitive
#         cleaned_text = re.sub(pattern, '', cleaned_text, flags=re.IGNORECASE)
    
#     return cleaned_text

import fitz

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







