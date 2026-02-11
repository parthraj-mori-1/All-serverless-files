import boto3
from io import BytesIO
import pandas as pd
from rapidfuzz import process, fuzz
import re
import os
from Keyword_mappings import aditya,bajaj,care,hdfc,icici,iffco,liberty,manipal,niva,reliance,royal,star


s3_client = boto3.client("s3")

excel_response_tf = s3_client.get_object(Bucket='landmark-policy-data', Key='Health - keyword.xlsx')
excel_file_tf = BytesIO(excel_response_tf['Body'].read())

excel_response_city = s3_client.get_object(Bucket='landmark-policy-data', Key='City Region Mapping 1.xlsx')
excel_file_city = BytesIO(excel_response_city['Body'].read())
df_city_region = pd.read_excel(excel_file_city)

excel_response_ins = s3_client.get_object(Bucket='landmark-policy-data', Key='Ins co master.xlsx')
excel_file_ins = BytesIO(excel_response_ins['Body'].read())
df_ins= pd.read_excel(excel_file_ins, sheet_name='Sheet1')

def find_sheet_by_name(company_name):
    """Find sheet name matching company name (case-insensitive)"""
    all_sheets = pd.ExcelFile(excel_file_tf).sheet_names
    for sheet in all_sheets:
        if sheet.lower() == company_name.lower():
            return sheet
    return None

def lookup_region(city, df):
    print("\n--- lookup_region ---")
    print("Input city:", city)

    if not city or 'City' not in df.columns or 'RegionName' not in df.columns:
        print("Missing city or required columns")
        return None

    city_clean = city.strip().lower()
    print("Cleaned city:", city_clean)

    df['City_clean'] = df['City'].str.strip().str.lower()
    match = df[df['City_clean'] == city_clean]

    if match.empty:
        print("No region found for:", city_clean)
        return None

    region = match['RegionName'].iloc[0]
    print("Matched region:", region)
    return region
def normalize_text_for_matching(text):
    """
    Normalize text by removing extra spaces for easier keyword matching
    """
    # Convert to lowercase
    text = text.lower()
    #text = re.sub(r"[:\-]", " ", text) 
    # Remove extra spaces, tabs, newlines
    text = ' '.join(text.split())
    return text

def lookup_category_details(company, pdf_text, insured_count, plan_name, product_name):

    matching_sheet = find_sheet_by_name(company)

    if matching_sheet:
        df_sheet = pd.read_excel(excel_file_tf, sheet_name=matching_sheet).fillna("")

    text = normalize_text_for_matching(pdf_text)
    company_functions = {
        "aditya": aditya.extract_aditya_policy_details,
        "bajaj": bajaj.extract_bajaj_policy_details,
        "care": care.extract_care_policy_details,
        "hdfc": hdfc.extract_hdfc_policy_details,
        "icici": icici.extract_icici_policy_details,
        "iffco": iffco.extract_iffco_policy_details,
        "liberty": liberty.extract_liberty_policy_details,
        "manipal": manipal.extract_manipal_policy_details,
        "niva": niva.extract_niva_policy_details,
        "reliance": reliance.extract_reliance_policy_details,
        "royal": royal.extract_royal_policy_details,
        "star": star.extract_star_policy_details,
    }

    
    func = company_functions.get(company.lower())
    
    if func:
        if company.lower() == "aditya":
            return func(text, df_sheet, insured_count, plan_name, product_name)
        else:
            return func(text, df_sheet, insured_count)

    return None


def map_company_name(extracted_name: str, threshold: int = 80):
    """
    Robust insurance company name matching:
    1) Pre-clean input and master list
    2) Use meaningful tokens to filter candidates
    3) Fuzzy match only inside correct group
    4) Token-overlap fallback
    5) Never returns wrong company name like SBI for RELIANCE
    """

    if 'InsCompanyName' not in df_ins.columns:
        raise ValueError("DataFrame must contain 'InsCompanyName' column")

    # ----------------------------
    # CLEAN MASTER LIST
    # ----------------------------
    df_ins['InsCompanyName'] = (
        df_ins['InsCompanyName']
        .astype(str)
        .str.replace(r"[^A-Za-z0-9 ]", " ", regex=True)
        .str.replace(r"\s+", " ", regex=True)
        .str.strip()
        .str.upper()
    )

    master_list = df_ins['InsCompanyName'].dropna().unique().tolist()

    # ----------------------------
    # VALIDATE INPUT
    # ----------------------------
    if not extracted_name or not isinstance(extracted_name, str):
        return None

    extracted_name = (
        extracted_name.strip()
        .upper()
        .replace(".", "")
    )
    print(extracted_name)
    if extracted_name == "MANIPAL":
        extracted_name ="MANIPALCIGNA"
    extracted_name = " ".join(extracted_name.split())  # normalize spaces
    print(extracted_name)
    # ----------------------------
    # DEFINE COMMON WORDS TO IGNORE
    # ----------------------------
    common_words = {
        "INSURANCE", "INSURER", "COMPANY", "LIMITED", "GENERAL",
        "LTD", "CO", "PVT", "LIFE", "HEALTH", "INDIA", "OF", "THE"
    }

    # ----------------------------
    # EXTRACT MEANINGFUL TOKENS
    # ----------------------------
    extracted_tokens = set(extracted_name.split()) - common_words

    # If nothing meaningful, fallback to plain fuzzy
    if not extracted_tokens:
        best = process.extractOne(extracted_name, master_list, scorer=fuzz.ratio)
        return best[0] if best and best[1] >= threshold else None

    # ----------------------------
    # 1) FILTER CANDIDATES BY TOKEN OVERLAP
    # ----------------------------
    filtered = []
    for name in master_list:
        name_tokens = set(name.split()) - common_words
        if extracted_tokens & name_tokens:
            filtered.append(name)

    # If meaningful company tokens found
    if filtered:
        best = process.extractOne(extracted_name, filtered, scorer=fuzz.ratio)

        if best and best[1] >= threshold:
            return best[0]

        # If fuzzy < threshold but token overlap exists → RETURN highest overlap
        overlap_scores = []
        for name in filtered:
            name_tokens = set(name.split()) - common_words
            overlap_scores.append((name, len(extracted_tokens & name_tokens)))

        best_token_match = max(overlap_scores, key=lambda x: x[1])
        print(best_token_match)
        if best_token_match[1] > 0:
            return best_token_match[0]

    # ----------------------------
    # 2) FINAL FALLBACK: Global fuzzy (VERY RARE)
    # ----------------------------
    best = process.extractOne(extracted_name, master_list, scorer=fuzz.ratio)
    return best[0] if best and best[1] >= threshold else None


