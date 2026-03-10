import boto3
from io import BytesIO
import pandas as pd
from rapidfuzz import process, fuzz
import re
import os


s3_client = boto3.client("s3")

excel_response_tf = s3_client.get_object(Bucket='landmark-policy-data', Key='TP Amount.xlsx')
excel_file_tf = BytesIO(excel_response_tf['Body'].read())
df_tf_premium = pd.read_excel(excel_file_tf, sheet_name='Petrol-Diesel-CNG').fillna("")
df_tp_premium = pd.read_excel(excel_file_tf, sheet_name='Electric').fillna("")
df_od_policy = pd.read_excel(excel_file_tf, sheet_name='keyword to product & category').fillna("")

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
    print("\n--- lookup_region ---")
    print("Input city:", city)

    if not city or 'City' not in df.columns or 'RegionName' not in df.columns:
        print("Missing city or required columns")
        return None

    city_clean = city.strip().lower()

    df['City_clean'] = df['City'].str.strip().str.lower()
    match = df[df['City_clean'] == city_clean]

    if match.empty:
        print("No region found for:", city_clean)
        return None

    region = match['RegionName'].iloc[0]
    print("Matched region:", region)
    return region


def extract_years_from_remark(remark):

    text = str(remark).lower()
    print("\n===== DEBUG START (ORIGINAL) =====")
    print("Input Text:", text)

    od_year = None
    tp_year = None

    # ----- OD MATCH -----
    od_pattern = r'(?:od policy period|own damage)[^0-9]*(\d+)\s*year'
    print("OD Pattern:", od_pattern)

    od_match = re.search(od_pattern, text)
    print("OD Match Object:", od_match)

    if od_match:
        print("OD Matched Value:", od_match.group(1))
        od_year = int(od_match.group(1))
    else:
        print("OD Not Matched")

    if "od policy period not" in text:
        print("OD explicitly marked as NOT showing")
        od_year = None

    # ----- TP MATCH -----
    tp_pattern = r'(?:tp policy|tp)[^0-9]*(\d+)\s*year'
    print("TP Pattern:", tp_pattern)

    tp_match = re.search(tp_pattern, text)
    print("TP Match Object:", tp_match)

    if tp_match:
        print("TP Matched Value:", tp_match.group(1))
        tp_year = int(tp_match.group(1))
    else:
        print("TP Not Matched")

    if "tp not" in text:
        print("TP explicitly marked as NOT showing")
        tp_year = None

    print("Final OD Year:", od_year)
    print("Final TP Year:", tp_year)
    print("===== DEBUG END =====\n")

    return od_year, tp_year


def extract_tp_passenger(remark):
    """
    Extract TP and Passenger values from remarks like:
    'please share TP - 14343 & Passenger - 6139'
    """
    text = remark.lower()
    m = re.search(r'tp\s*[:=\-]?\s*(\d+).*?passenger\s*[:=\-]?\s*(\d+)', text)
    if m:
        tp = int(m.group(1))
        passenger = int(m.group(2))
        return tp, passenger
    return None, None




def lookup_vehicle_details(tp_premium, df_tf_premium, df_tp_premium, od_year, tp_year):
    print("\n--- lookup_vehicle_details ---")
    print("Input TP Premium:", tp_premium)

    if tp_premium is None:
        print("TP premium is None")
        return None

    df_tp_premium['remark_clean'] = (
        df_tp_premium["Remark"].astype(str).apply(normalize_keyword)
    )
    df_tf_premium['remark_clean'] = (
        df_tf_premium["Remark"].astype(str).apply(normalize_keyword)
    )
    print("Checking TF Premium File...")
    tf_match = df_tf_premium[df_tf_premium['TP_Premium'] == tp_premium]
    if not tf_match.empty:
        print("Found match in TF Premium File")
        if (len(tf_match)==1):
            remark= tf_match["remark_clean"].iloc[0]
            tp, passenger= extract_tp_passenger(remark)
            #print(tp, passenger)
            if remark:
                return{
                    'productName': tf_match['Product'].iloc[0],
                    'category': tf_match['Category'].iloc[0],
                    'productCategory': tf_match['Category'].iloc[0],
                    'riskCategory': tf_match['Risk Category'].iloc[0],
                    'thirdParty': tp,
                    'passanger': passenger
                }

            return {
                'productName': tf_match['Product'].iloc[0],
                'category': tf_match['Category'].iloc[0],
                'productCategory': tf_match['Category'].iloc[0],
                'riskCategory': tf_match['Risk Category'].iloc[0]
            }

        if (len(tf_match)>1):
            for idx, row in tf_match.iterrows():
                remark = row.get("remark_clean", "")
                #print("remark : ", remark)
                od_y, tp_y = extract_years_from_remark(remark)

                #print("\nChecking remark ->", remark)
                #print("  Extracted:", od_y, tp_y)

                # Match condition: remark-years == actual-policy-years
                if (od_y == od_year) and (tp_y == tp_year):
                    #print("  ✓ Selected by remark match:", row['Product'])
                    return {
                        'category': row['Category'],
                        'productCategory': row['Category'],
                        'productName': row['Product'],
                        'riskCategory': row['Risk Category']
                    }

            print("\n⚠ No remark match found → returning first match.")
            return {
                'productName': tf_match['Product'].iloc[0],
                'category': tf_match['Category'].iloc[0],
                'productCategory': tf_match['Category'].iloc[0],
                'riskCategory': tf_match['Risk Category'].iloc[0]
            }

    print("Checking TP Premium File...")
    tp_match = df_tp_premium[df_tp_premium['TP_Premium'] == tp_premium]
    if not tp_match.empty:
        print("Found match in TP Premium File")
        print("len of tp_match : ",len(tp_match))
        print(tp_match)
        if (len(tp_match)==1):
            remark= tp_match["remark_clean"].iloc[0]
            tp, passenger= extract_tp_passenger(remark)
            if remark:
                return{
                    'productName': tp_match['Product'].iloc[0],
                    'category': tp_match['Category'].iloc[0],
                    'productCategory': tp_match['Category'].iloc[0],
                    'riskCategory': tp_match['Risk Category'].iloc[0],
                    'thirdParty': tp,
                    'passanger': passenger
                }

            #print(tp_match.iloc[0])
            return {
                'productName': tp_match['Product'].iloc[0],
                'category': tp_match['Category'].iloc[0],
                'productCategory': tp_match['Category'].iloc[0],
                'riskCategory': tp_match['Risk Category'].iloc[0]
            }
            
        if (len(tp_match)>1):
            for idx, row in tp_match.iterrows():
                remark = row.get("remark_clean", "")
                od_y, tp_y = extract_years_from_remark(remark)

                print("\nChecking remark ->", remark)
                #print("  Extracted:", od_y, tp_y)

                # Match condition: remark-years == actual-policy-years
                if (od_y == od_year) and (tp_y == tp_year):
                    #print("  ✓ Selected by remark match:", row['Product'])
                    return {
                        'category': row['Category'],
                        'productCategory': row['Category'],
                        'productName': row['Product'],
                        'riskCategory': row['Risk Category']
                    }

            print("\n⚠ No remark match found → returning first match.")
            return {
                'productName': tp_match['Product'].iloc[0],
                'category': tp_match['Category'].iloc[0],
                'productCategory': tp_match['Category'].iloc[0],
                'riskCategory': tp_match['Risk Category'].iloc[0]
            }


    print("No vehicle details found for TP Premium:", tp_premium)
    return None




# def resolve_tp_with_fallback(
#     tp_premium,
#     tp_context,
#     df_tf_premium,
#     df_tp_premium,
#     od_year,
#     tp_year
# ):
#     # 1️⃣ If TP exists in context, trust it
#     if amount_exists_in_context(tp_premium, tp_context):
#         print("✅ TP exists in context. Running primary lookup.")
#         result = lookup_vehicle_details(
#             tp_premium,
#             df_tf_premium,
#             df_tp_premium,
#             od_year,
#             tp_year
#         )
#         if result:
#             return result

#     print("⚠ Primary TP failed or not in context. Trying fallback amounts...")

#     # 2️⃣ Try other amounts found in context
#     candidate_amounts = extract_amounts_from_context(tp_context)
#     print("Candidate TP amounts from context:", candidate_amounts)

#     for amt in candidate_amounts:
#         if not amount_exists_in_context(amt, tp_context):
#             continue

#         result = lookup_vehicle_details(
#             amt,
#             df_tf_premium,
#             df_tp_premium,
#             od_year,
#             tp_year
#         )
#         if result:
#             print("✅ Fallback TP resolved:", amt)
#             return result

#     print("❌ No TP could be resolved.")
#     return None




def normalize_keyword(t: str):
    if not isinstance(t, str):
        return ""
    t = t.lower()
    t = re.sub(r"[^a-z0-9]+", " ", t)  # replace punctuation/newlines
    t = re.sub(r"\s+", " ", t)        # collapse multiple spaces
    return t.strip()



def lookup_policy_by_keyword_and_company(pdf_text, insurer_name, df_od_policy, od_year, tp_year):
    print("\n--- lookup_policy_by_keyword_and_company ---")

    if not insurer_name or not pdf_text:
        print("  Missing insurer_name or pdf_text")
        return None

    pdf_norm = normalize_keyword(pdf_text)
    #insurer_name_lower = insurer_name.strip().lower()
    if "zurich" in insurer_name.lower():
        insurer_name = "zurich"
    elif "new india" in insurer_name.lower():
        insurer_name = "new india"
    insurer_name_lower = insurer_name.strip().lower()

    df_od_policy['keyword_clean'] = (
        df_od_policy['Keywords'].astype(str).apply(normalize_keyword)
    )
    df_od_policy['insurer_clean'] = (
        df_od_policy['Ins co name'].astype(str).str.strip().str.lower()
    )
    df_od_policy['remark_clean'] = (
        df_od_policy["Remark"].astype(str).apply(normalize_keyword)
    )

    # Step 1: Filter by company
    print("\nStep 1: Filtering by Company Name...")
    company_matches = df_od_policy[
        df_od_policy['insurer_clean'].apply(
            lambda excel_ins: excel_ins != "" and excel_ins in insurer_name_lower
        )
    ]

    if company_matches.empty:
        print("  No company match found for:", insurer_name_lower)
        return None

    print(f"✓ Found {len(company_matches)} matching company rows")

    # Step 2: Keyword match (prefer longer keywords)
    print("\nStep 2: Checking normalized keywords...")

    company_matches = company_matches.copy()
    company_matches["kw_len"] = company_matches["keyword_clean"].str.len()
    company_matches = company_matches.sort_values("kw_len", ascending=False)

    matched_rows = []

    for _, row in company_matches.iterrows():
        keyword_norm = row['keyword_clean']

        if keyword_norm and keyword_norm in pdf_norm:
            print("Matched:", keyword_norm)
            row = row.copy()
            row["is_standalone_od"] = (
                "stand alone own damage" in keyword_norm or
                "standalone own damage" in keyword_norm
            )
            matched_rows.append(row)


    if not matched_rows:
        print(" No keyword match found for matched company rows")
        return None

    # ---------- SINGLE ROW ----------
    if len(matched_rows) == 1:
        row = matched_rows[0]
        remark = row.get("remark_clean", "")
        is_standalone_od = row.get("is_standalone_od", False)
        print(is_standalone_od)

        # If remark missing, accept match
        if not remark:
            print("⚠️ No remark found → accepting match without year validation")
            return {
                'category': row['Category'],
                'productCategory': row['Category'],
                'productName': row['Product'],
                'riskCategory': row['Risk Category'],
                'isStandaloneOD': is_standalone_od
            }

        od_y, tp_y = extract_years_from_remark(remark)

        if is_standalone_od:
            print("✓ Standalone OD policy detected")
            if od_y != od_year:
                print("❌ OD year mismatch → blank")
                return None
        else:
            if od_y != od_year or tp_y != tp_year:
                print("❌ Year mismatch → blank")
                return None

        return {
            'category': row['Category'],
            'productCategory': row['Category'],
            'productName': row['Product'],
            'riskCategory': row['Risk Category'],
            'isStandaloneOD': is_standalone_od
        }
    # If multiple rows but all have empty remark → return first match
    if len(matched_rows) > 1:
        if all(not row.get("remark_clean", "") for row in matched_rows):
            print("⚠️ Multiple matches but no remarks in any row → returning first match")
            row = matched_rows[0]
            return {
                'category': row['Category'],
                'productCategory': row['Category'],
                'productName': row['Product'],
                'riskCategory': row['Risk Category'],
                'isStandaloneOD': row.get("is_standalone_od", False)
            }

    # ---------- MULTIPLE ROWS ----------
    print("\nPolicy Extracted => OD:", od_year, "TP:", tp_year)

    for row in matched_rows:
        remark = row.get("remark_clean", "")
        is_standalone_od = row.get("is_standalone_od", False)
        od_y, tp_y = extract_years_from_remark(remark)

        if is_standalone_od:
            print("✓ Standalone OD policy detected")
            if od_y == od_year:
                return {
                    'category': row['Category'],
                    'productCategory': row['Category'],
                    'productName': row['Product'],
                    'riskCategory': row['Risk Category'],
                    'isStandaloneOD': True
                }
        else:
            if od_y == od_year and tp_y == tp_year:
                return {
                    'category': row['Category'],
                    'productCategory': row['Category'],
                    'productName': row['Product'],
                    'riskCategory': row['Risk Category'],
                    'isStandaloneOD': False
                }

    print("❌ No remark match found → returning blank")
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
        .str.replace(r"[^A-Za-z0-9() ]", " ", regex=True)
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

    extracted_name = " ".join(extracted_name.split())  # normalize spaces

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
        if best_token_match[1] > 0:
            return best_token_match[0]

    # ----------------------------
    # 2) FINAL FALLBACK: Global fuzzy (VERY RARE)
    # ----------------------------
    best = process.extractOne(extracted_name, master_list, scorer=fuzz.ratio)
    return best[0] if best and best[1] >= threshold else None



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
    print(extracted_name)
    extracted_model = (extracted_model or "").strip().upper()
    print(extracted_model)
    model_tokens = set(extracted_model.split())

    # --- Common non-distinct words ---
    common_words = {"PRIVATE", "COMPANY", "LIMITED", "INDIA", "CO", "PVT", "TWO","WHEELER","SCOOTER"}
    extracted_tokens = set(extracted_name.split()) - common_words
    #print(f"Extracted tokens: {extracted_tokens}")
    for token in extracted_tokens:
        if token in df_make['Make'].unique():
            print(token)
            #print(f"[DIRECT TOKEN MATCH] {token} → selected make")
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

    #print(f"Filtered candidates: {filtered_master}")

    if not filtered_master:
        filtered_master = master_list

    # --- Step 5: Fuzzy match ---
    best_match = process.extractOne(
        extracted_name,
        filtered_master,
        scorer=fuzz.token_sort_ratio
    )
    #print(f"Best match: {best_match}")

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



