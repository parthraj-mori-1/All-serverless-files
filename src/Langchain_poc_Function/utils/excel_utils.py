import boto3
from io import BytesIO
import pandas as pd
from rapidfuzz import process, fuzz


s3_client = boto3.client("s3")
excel_response_tf = s3_client.get_object(Bucket='landmark-policy-data', Key='TP Amount.xlsx')
excel_file_tf = BytesIO(excel_response_tf['Body'].read())
df_tf_premium = pd.read_excel(excel_file_tf, sheet_name='Petrol-Diesel-CNG')
df_tp_premium = pd.read_excel(excel_file_tf, sheet_name='Electric')
df_od_policy = pd.read_excel(excel_file_tf, sheet_name='keyword to product & category')

excel_response_city = s3_client.get_object(Bucket='landmark-policy-data', Key='City Region Mapping 1.xlsx')
excel_file_city = BytesIO(excel_response_city['Body'].read())
df_city_region = pd.read_excel(excel_file_city)

excel_response_ins = s3_client.get_object(Bucket='landmark-policy-data', Key='Ins co master.xlsx')
excel_file_ins = BytesIO(excel_response_ins['Body'].read())
df_ins= pd.read_excel(excel_file_ins, sheet_name='Sheet1')

excel_response_make = s3_client.get_object(Bucket='landmark-policy-data', Key='MakeMaster.xlsx')
excel_file_make = BytesIO(excel_response_make['Body'].read())
df_make= pd.read_excel(excel_file_make, sheet_name='Sheet1')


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
    tf_match = df_tf_premium[df_tf_premium['TP_Premium'] == tp_premium]
    if not tf_match.empty:
        return {
            'productName': tf_match['Product'].iloc[0],
            'category': tf_match['Category'].iloc[0],
            'productCategory': tf_match['Category'].iloc[0],
            'riskCategory': tf_match['Risk Category'].iloc[0]
        }
    tp_match = df_tp_premium[df_tp_premium['TP_Premium'] == tp_premium]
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
            print(keyword)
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

def map_make_name(extracted_name: str, extracted_model: str, threshold: int = 75):
    """
    Map extracted vehicle make to closest match in master list.
    Uses both 'Make' and 'Model' columns for higher accuracy.
    Prioritizes exact token matches and model-based filtering.
    """

    if 'Make' not in df_make.columns or 'Model' not in df_make.columns:
        raise ValueError("DataFrame must contain both 'Make' and 'Model' columns")

    # --- Clean master list ---
    df_make['Make'] = df_make['Make'].astype(str).str.strip().str.upper()
    df_make['Model'] = df_make['Model'].astype(str).str.strip().str.upper()

    if not extracted_name or not isinstance(extracted_name, str) or extracted_name.strip() == "":
        return None

    # --- Normalize extracted values ---
    extracted_name = extracted_name.strip().upper()
    extracted_model = (extracted_model or "").strip().upper()
    model_tokens = set(extracted_model.split())

    # --- Common non-distinct words ---
    common_words = {"PRIVATE", "COMPANY", "LIMITED", "INDIA", "CO", "PVT", "TWO","WHEELER","SCOOTER"}
    extracted_tokens = set(extracted_name.split()) - common_words
    print(f"Extracted tokens: {extracted_tokens}")
    for token in extracted_tokens:
        if token in df_make['Make'].unique():
            print(f"[DIRECT TOKEN MATCH] {token} → selected make")
            return token

    # --- Step 1: Filter by model (combine all model matches) ---
    filtered_parts = []

    if model_tokens:
        for model_token in model_tokens:
            if model_token:
                matches = df_make[df_make['Model'].str.contains(model_token, case=False, na=False)]
                if not matches.empty:
                    filtered_parts.append(matches)
                print(f"Filtered by model ({model_token}): {len(matches)} entries")

        if filtered_parts:
            filtered_df = pd.concat(filtered_parts).drop_duplicates()
        else:
            filtered_df = df_make.copy()
    else:
        filtered_df = df_make.copy()

    print(f"Total filtered entries after model filtering: {len(filtered_df)}")

    # ---  NEW STEP: If only one make exists in filtered models, take it ---
    unique_makes = filtered_df['Make'].unique()
    if len(unique_makes) == 1:
        print(f"Only one make found for model '{extracted_model}': {unique_makes[0]}")
        return unique_makes[0]

    # --- Step 2: Fallback if still empty ---
    if filtered_df.empty:
        filtered_df = df_make.copy()

    master_list = filtered_df['Make'].dropna().unique().tolist()

    # --- Step 3: Exact token match ---
    for token in extracted_tokens:
        if token in master_list:
            print(f"Exact token match found: {token}")
            return token

    # --- Step 4: Filter candidates sharing relevant tokens ---
    filtered_master = [
        name for name in master_list
        if name.startswith(next(iter(extracted_tokens), "")) or
           extracted_tokens & (set(name.split()) - common_words)
    ]

    print(f"Filtered candidates: {filtered_master}")

    if not filtered_master:
        filtered_master = master_list

    # --- Step 5: Fuzzy match ---
    best_match = process.extractOne(
        extracted_name,
        filtered_master,
        scorer=fuzz.token_sort_ratio
    )
    print(f"Best match: {best_match}")

    if best_match and best_match[1] >= threshold:
        return best_match[0]

    return extracted_name



def split_model_and_variant(extracted_model: str, make: str, df_make, existing_variant=None):
    """
    Splits extracted_model into model + variant.
    
    Fallback rules:
      • If logic generates a non-empty variant → use it.
      • If logic produces empty/None variant → keep existing_variant (if present).
      • Never wipe out a valid existing variant.
    """

    # Backup original variant
    original_variant = existing_variant

    if not extracted_model or not isinstance(extracted_model, str):
        return None, original_variant

    extracted_model_clean = extracted_model.upper().strip()
    tokens = extracted_model_clean.split()

    # Filter master list for this make
    make_df = df_make[df_make['Make'].str.upper() == make.upper()]
    valid_models = make_df['Model'].str.upper().unique().tolist()

    # -------------------------
    # Step 1: exact token match
    # -------------------------
    model = None
    for token in tokens:
        if token in valid_models:
            model = token
            break

    # -------------------------
    # Step 2: fuzzy fallback
    # -------------------------
    if not model:
        best = process.extractOne(
            extracted_model_clean, 
            valid_models, 
            scorer=fuzz.token_set_ratio
        )
        model = best[0] if best and best[1] >= 80 else extracted_model_clean

    # -------------------------
    # Step 3: Build variant
    # -------------------------
    variant_tokens = [t for t in tokens if t != model]
    variant = " ".join(variant_tokens).strip()

    # If variant empty → fallback to original if valid
    if not variant or variant in ["", " ", None]:
        if original_variant not in [None, "", " ", "NONE", "N/A"]:
            variant = original_variant
        else:
            variant = None

    return model, variant



