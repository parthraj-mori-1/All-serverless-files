import boto3
from io import BytesIO
import pandas as pd
from rapidfuzz import process, fuzz


s3_client = boto3.client("s3")
excel_response_tf = s3_client.get_object(Bucket='landmark-policy-data', Key='TP Amount.xlsx')
excel_file_tf = BytesIO(excel_response_tf['Body'].read())
df_tf_premium = pd.read_excel(excel_file_tf, sheet_name='Sheet1')
df_tp_premium = pd.read_excel(excel_file_tf, sheet_name='Electric')
df_od_policy = pd.read_excel(excel_file_tf, sheet_name='SAOD - keyword')

excel_response_city = s3_client.get_object(Bucket='landmark-policy-data', Key='City Region Mapping 1.xlsx')
excel_file_city = BytesIO(excel_response_city['Body'].read())
df_city_region = pd.read_excel(excel_file_city)

excel_response_ins = s3_client.get_object(Bucket='landmark-policy-data', Key='Ins co master.xlsx')
excel_file_ins = BytesIO(excel_response_ins['Body'].read())
df_ins= pd.read_excel(excel_file_ins, sheet_name='Sheet1')


def lookup_region(city, df):
    if not city or 'City' not in df.columns or 'RegionName' not in df.columns:
        return None
    city_clean = city.strip().lower()
    df['City_clean'] = df['City'].str.strip().str.lower()
    match = df[df['City_clean'] == city_clean]
    return match['RegionName'].iloc[0] if not match.empty else None

def lookup_vehicle_details(tp_premium, df_tf_premium, df_tp_premium):
    if tp_premium is None:
        return None
    tf_match = df_tf_premium[df_tf_premium['TariffPremium'] == tp_premium]
    if not tf_match.empty:
        return {
            'productName': tf_match['Product'].iloc[0],
            'category': tf_match['Category'].iloc[0],
            'productCategory': tf_match['Category'].iloc[0],
            'riskCategory': tf_match['Risk Category'].iloc[0]
        }
    tp_match = df_tp_premium[df_tp_premium['TP Premium'] == tp_premium]
    if not tp_match.empty:
        return {
            'productName': tp_match['Product'].iloc[0],
            'category': tp_match['Category'].iloc[0],
            'productCategory': tp_match['Category'].iloc[0],
            'riskCategory': tp_match['Risk Category'].iloc[0]
        }
    return None

def lookup_policy_by_keyword_and_company(pdf_text, insurer_name, df_od_policy):
    """
    Match both keyword (exact match in PDF text) and insurance company (partial match).
    Returns category and product if both match.
    """
    if not insurer_name or not pdf_text:
        return None

    pdf_text_lower = pdf_text.lower()
    insurer_name_lower = insurer_name.strip().lower()

    # Normalize and create lowercase columns for matching
    df_od_policy['keyword_clean'] = df_od_policy['Keywords'].astype(str).str.strip().str.lower()
    df_od_policy['insurer_clean'] = df_od_policy['Ins co name'].astype(str).str.strip().str.lower()

    for _, row in df_od_policy.iterrows():
        keyword = row['keyword_clean']
        company_name = row['insurer_clean']

        # Exact keyword match in PDF
        if keyword in pdf_text_lower:
            # Partial company name match
            if company_name in insurer_name_lower or insurer_name_lower in company_name:
                return {
                    'category': row['Category'],
                    'productCategory':row['Category'],
                    'productName': row['Product'],
                    'riskCategory':row['Risk Category']
                }

    return None

def map_company_name(extracted_name: str, threshold: int = 80):
    """
    Map extracted insurance company name to closest match in master list.
    Prevents false positives when multiple insurers share common words like
    'INSURANCE COMPANY LIMITED'.
    """

    if 'InsCompanyName' not in df_ins.columns:
        raise ValueError("DataFrame must contain 'InsCompanyName' column")

    # Clean and prepare master list
    df_ins['InsCompanyName'] = (
        df_ins['InsCompanyName']
        .astype(str)
        .str.strip()
        .str.upper()
    )
    master_list = df_ins['InsCompanyName'].dropna().unique().tolist()
    print(master_list)

    if not extracted_name or not isinstance(extracted_name, str) or extracted_name.strip() == "":
        return None

    extracted_name = extracted_name.strip().upper()

    # Pre-filter: only keep master names that share at least one unique token (excluding common ones)
    common_words = {"INSURANCE", "COMPANY", "LIMITED", "GENERAL", "LIFE", "HEALTH", "INDIA", "OF", "THE"}
    extracted_tokens = set(extracted_name.split()) - common_words
    print(extracted_tokens)

    filtered_master = [
        name for name in master_list
        if extracted_tokens & (set(name.split()) - common_words)
    ]
    print(filtered_master)
    # If nothing remains, fallback to all
    if not filtered_master:
        filtered_master = master_list

    # Fuzzy match on filtered set
    best_match = process.extractOne(
        extracted_name,
        filtered_master,
        scorer=fuzz.token_sort_ratio
    )
    print(best_match)
    if best_match and best_match[1] >= threshold:
        return best_match[0]
    return None
