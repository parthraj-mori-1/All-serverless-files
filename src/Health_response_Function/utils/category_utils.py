import pandas as pd
import re

def policy_type_near_business_type(text, policy_type, window=40):
    """
    Check if policy_type appears within ±window chars of 'business type'
    """
    if not policy_type:
        return False

    text = text.lower()
    policy_type = policy_type.lower()

    for m in re.finditer(r"business\s*type", text):
        start = max(0, m.start() - window)
        end = min(len(text), m.end() + window)
        chunk = text[start:end]
        if policy_type in chunk:
            return True

    return False

def policy_type_near_policy_category(text, policy_type, window=40):
    """
    Check if policy_type appears within ±window chars of 'business type'
    """
    if not policy_type:
        return False

    text = text.lower()
    policy_type = policy_type.lower()

    for m in re.finditer(r"policy\s*category", text):
        start = max(0, m.start() - window)
        end = min(len(text), m.end() + window)
        chunk = text[start:end]
        if policy_type in chunk:
            return True

    return False


def extract_care_policy_details(extracted_text, company_df, insured_count):
    print("\n===== CARE POLICY EXTRACTION START =====")
    text_lower = extracted_text.lower()

    print("Available columns:", company_df.columns.tolist())
    print("Text length:", len(text_lower))

    # ---------- STEP 1 ----------
    print("\n--- STEP 1 : Category Keywords ---")
    def check_category(val):
        kw = str(val).lower().strip() if pd.notna(val) else ""
        match = kw in text_lower if kw else False
        print(f"Category keyword '{kw}' -> {match}")
        return match

    df1 = company_df[company_df['Category Keywords'].apply(check_category)]
    print(f"Step 1 result rows: {len(df1)}")

    if df1.empty:
        print("❌ No category match")
        return None

    # ---------- STEP 2 ----------
    print("\n--- STEP 2 : Product Keywords ---")
    def check_product_keywords(val):
        kw = str(val).lower().strip() if pd.notna(val) else ""
        match = kw in text_lower if kw else False
        print(f"Product keyword '{kw}' -> {match}")
        return match

    df2 = df1[df1['Product / Risk Category - Keywords 2'].apply(check_product_keywords)]
    print(f"Step 2 result rows: {len(df2)}")

    if df2.empty:
        print("❌ No product keyword match")
        return None

    if len(df2) > 1:
        company_name = str(df2.iloc[0]['Ins co name']).lower().strip()
        print(f"Filtering company name matches: {company_name}")

        df2_filtered = df2[
            df2['Product / Risk Category - Keywords 2']
            .fillna("")
            .str.lower()
            .apply(lambda x: x != company_name)
        ]

        if not df2_filtered.empty:
            df2 = df2_filtered
            print("Company-name-only rows removed")

    # ---------- STEP 3 ----------
    print("\n--- STEP 3 : Keywords 3 ---")
    def check_keywords_3(val):
        kw = str(val).lower().strip() if pd.notna(val) else ""

        if not kw:
            print("Keywords 3 blank -> INCLUDED")
            return True

        if kw == "consider last year insurance com.":
            kw = "previous insurer details of the insured"

        match = kw in text_lower
        print(f"Keywords 3 '{kw}' -> {match}")
        return match

    df3 = df2[df2['Keywords 3'].apply(check_keywords_3)]
    print(f"Step 3 result rows: {len(df3)}")

    if df3.empty:
        print("❌ No Keywords 3 match")
        return None

    row = df3.iloc[0]
    print("✅ CARE POLICY SELECTED")

    return {
        "Product": row['Product'],
        "Category": row['Category'],
        "subCategory": row['Risk Category '],
        "ProposalType": row['POLICY TYPE']
    }

def extract_liberty_policy_details(extracted_text, company_df, insured_count):
    print("\n===== LIBERTY POLICY EXTRACTION START =====")
    text_lower = extracted_text.lower()

    # ---------- STEP 1 ----------
    print("\n--- STEP 1 : Category Keywords ---")
    df1 = company_df[
        company_df['Category Keywords']
        .fillna("")
        .str.lower()
        .apply(lambda x: x in text_lower if x else False)
    ]

    print(f"Step 1 matched rows: {len(df1)}")
    if df1.empty:
        print("❌ No category match")
        return None

    # ---------- STEP 2 ----------
    print(f"=== STEP 2 - Product Keywords ===\n")
    
    step2_results = []
    
    for idx, row in df1.iterrows():
        keyword = str(row['Product / Risk Category - Keywords 2']).lower().strip() if pd.notna(row['Product / Risk Category - Keywords 2']) else ""
        risk_category = str(row['Risk Category ']).lower().strip() if pd.notna(row['Risk Category ']) else ""
        
        if not keyword:
            continue

        if "[refer plan name]" in keyword:
            parts = keyword.split("[refer plan name]")[0].strip()
            
            plan_name_part = parts
            print(plan_name_part)
            # Remove common prefixes
            for prefix in ["secure health connect", "health connect supra", "liberty health connect", "liberty individual personal accident"]:
                if plan_name_part.startswith(prefix):
                    plan_name_part = prefix
                    break
            
            # Now match the extracted plan name OR risk category against text
            match_risk_cat = risk_category in text_lower
            match_plan_name = plan_name_part in text_lower
            if match_risk_cat or match_plan_name:
                step2_results.append(idx)
                print(f"  ✓ MATCH")
            else:
                print(f"  ✗ NO MATCH")
                
        else:
            # Direct keyword match
            match = keyword in text_lower
            print(f"Row {idx}: Direct keyword match '{keyword}' -> {match}")
            if match:
                step2_results.append(idx)
    
    df2 = df1.loc[step2_results] if step2_results else df1.iloc[0:0]
    
    if df2.empty:
        print("\nNo matches in Step 2")
        return None
    
    print(f"\nStep 2 Results: {len(df2)} rows matched\n")

    # ---------- STEP 3 ----------
    print("\n--- STEP 3 : Keywords 3 ---")
    step3_results = []

    for idx, row in df2.iterrows():
        kw3 = str(row['Keywords 3']).lower().strip()
        policy_type = str(row['POLICY TYPE']).lower().strip()

        if not kw3:
            print(f"Row {idx}: Keywords 3 blank -> INCLUDED")
            step3_results.append(idx)
            continue

        if "bussiness type" in kw3:
            match = policy_type_near_business_type(text_lower, policy_type)
            print(f"Policy type '{policy_type}' -> {match}")
            if match:
                step3_results.append(idx)
        else:
            match = kw3 in text_lower
            print(f"Keyword '{kw3}' -> {match}")
            if match:
                step3_results.append(idx)

    df3 = df2.loc[step3_results]
    print(f"Step 3 matched rows: {len(df3)}")

    if df3.empty:
        print("❌ No Keywords 3 match")
        return None

    row = df3.iloc[0]
    category = "MULTI INDIVIDUAL" if row['Category']=="INDIVIDUAL" and insured_count > 1 else "INDIVIDUAL"

    print("✅ LIBERTY POLICY SELECTED")
    return {
        "Product": row['Product'],
        "Category": category,
        "subCategory": row['Risk Category '],
        "ProposalType": row['POLICY TYPE']
    }
def extract_reliance_policy_details(extracted_text, company_df, insured_count):
    print("\n===== RELIANCE POLICY EXTRACTION START =====")

    import re
    text_lower = extracted_text.lower()
    text_cleaned = re.sub(r'[:\()[\]]', ' ', text_lower)
    text_cleaned = ' '.join(text_cleaned.split())

    insured_member_based = False

    # ---------- STEP 1 ----------
    print("\n--- STEP 1 : CATEGORY KEYWORDS ---")

    def check_category_keywords(val):
        nonlocal insured_member_based

        if pd.isna(val):
            print("Category keyword: NULL -> ❌")
            return False

        keyword = str(val).lower().strip()
        print(f"Checking category keyword: '{keyword}'")

        if "insured" in keyword and "member" in keyword:
            insured_member_based = True
            print("✓ Insured-member-based category detected")
            return True

        keyword_cleaned = re.sub(r'[:\()[\]]', ' ', keyword)
        keyword_cleaned = ' '.join(keyword_cleaned.split())

        match = keyword_cleaned in text_cleaned
        print(f"Keyword '{keyword_cleaned}' -> {match}")
        return match

    df1 = company_df[
        company_df['Category Keywords'].fillna("").apply(check_category_keywords)
    ]

    print(f"STEP 1 RESULT ROWS: {len(df1)}")
    if df1.empty:
        print("❌ No category match")
        return None

    # ---------- STEP 2 ----------
    print("\n--- STEP 2 : PRODUCT KEYWORDS ---")

    def check_product_keywords(row):
        keyword = str(row['Product / Risk Category - Keywords 2']).lower().strip()
        risk_category = str(row['Risk Category ']).lower().strip()

        print(f"\nProduct keyword: '{keyword}'")

        if "[name of insurance product ]" in keyword:
            risk_cleaned = re.sub(r'[:\()[\]]', ' ', risk_category)
            risk_cleaned = ' '.join(risk_cleaned.split())
            match = risk_cleaned in text_cleaned
            print(f"Placeholder → Risk category '{risk_cleaned}' -> {match}")
            return match

        keyword_cleaned = re.sub(r'[:\()[\]]', ' ', keyword)
        keyword_cleaned = ' '.join(keyword_cleaned.split())
        match = keyword_cleaned in text_cleaned
        print(f"Direct product keyword '{keyword_cleaned}' -> {match}")
        return match

    df2 = df1[df1.apply(check_product_keywords, axis=1)]
    print(f"\nSTEP 2 RESULT ROWS: {len(df2)}")

    if df2.empty:
        print("❌ No product keyword match")
        return None

    # ---------- STEP 3 ----------
    print("\n--- STEP 3 : KEYWORDS 3 ---")

    def check_keywords_3(row):
        kw3 = str(row['Keywords 3']).lower().strip()
        policy_type = str(row['POLICY TYPE']).lower().strip()

        if not kw3:
            print("Keywords 3 blank -> INCLUDED")
            return True

        print(f"Keywords 3: '{kw3}'")

        if "business type" in kw3:
            policy_cleaned = re.sub(r'[:\()[\]]', ' ', policy_type)
            policy_cleaned = ' '.join(policy_cleaned.split())
            match =policy_type_near_business_type(text_cleaned, policy_cleaned)
            print(f"Policy type '{policy_cleaned}' -> {match}")
            return match

        kw3_cleaned = re.sub(r'[:\()[\]]', ' ', kw3)
        kw3_cleaned = ' '.join(kw3_cleaned.split())
        match = kw3_cleaned in text_cleaned
        print(f"Keyword '{kw3_cleaned}' -> {match}")
        return match

    df3 = df2[df2.apply(check_keywords_3, axis=1)]
    print(f"\nSTEP 3 RESULT ROWS: {len(df3)}")

    if df3.empty:
        print("❌ No Keywords 3 match")
        return None

    # ---------- FINAL ----------
    row = df3.iloc[0]
    category = str(row['Category']).upper()

    if insured_member_based:
        category = "INDIVIDUAL" if insured_count == 1 else "MULTI INDIVIDUAL"
        print("Category derived from insured count")

    elif "INDIVIDUAL" in category and insured_count > 1:
        category = "MULTI INDIVIDUAL"
        print("Individual → Multi Individual override")

    print("✅ RELIANCE POLICY SELECTED")
    return {
        "Product": row['Product'],
        "Category": category,
        "subCategory": row['Risk Category '],
        "ProposalType": row['POLICY TYPE']
    }
def extract_manipal_policy_details(extracted_text, company_df, insured_count):
    print("\n===== MANIPAL POLICY EXTRACTION START =====")

    import re
    text_lower = extracted_text.lower()
    text_cleaned = re.sub(r'[:\()[\]]', ' ', text_lower)
    text_cleaned = ' '.join(text_cleaned.split())

    # ---------- STEP 1 ----------
    print("\n--- STEP 1 : CATEGORY KEYWORDS ---")

    def check_category_keywords(val):
        if pd.isna(val):
            print("Category keyword NULL -> ❌")
            return False

        keyword = str(val).lower().strip()
        print(f"Checking category keyword '{keyword}'")

        if "based on insured detail" in keyword:
            print("✓ Based on insured detail -> INCLUDED")
            return True

        keyword_cleaned = re.sub(r'[:\()[\]]', ' ', keyword)
        keyword_cleaned = ' '.join(keyword_cleaned.split())
        match = keyword_cleaned in text_cleaned
        print(f"Keyword '{keyword_cleaned}' -> {match}")
        return match

    df1 = company_df[
        company_df['Category Keywords'].fillna("").apply(check_category_keywords)
    ]

    print(f"STEP 1 RESULT ROWS: {len(df1)}")
    if df1.empty:
        return None

    # ---------- STEP 2 ----------
    print("\n--- STEP 2 : PRODUCT KEYWORDS ---")

    def check_product_keywords(row):
        keyword = str(row['Product / Risk Category - Keywords 2']).lower().strip()
        keyword_cleaned = re.sub(r'[:\()[\]]', ' ', keyword)
        keyword_cleaned = ' '.join(keyword_cleaned.split())
        match = keyword_cleaned in text_cleaned
        print(f"Product keyword '{keyword_cleaned}' -> {match}")
        return match

    df2 = df1[df1.apply(check_product_keywords, axis=1)]
    print(f"STEP 2 RESULT ROWS: {len(df2)}")

    if df2.empty:
        return None

    # ---------- STEP 3 ----------
    print("\n--- STEP 3 : KEYWORDS 3 ---")

    def check_keywords_3(row):
        kw3 = str(row['Keywords 3']).lower().strip()
        policy_type = str(row['POLICY TYPE']).lower().strip()

        if not kw3:
            print("Keywords 3 blank -> INCLUDED")
            return True

        if "policy category" in kw3:
            policy_cleaned = re.sub(r'[:\()[\]]', ' ', policy_type)
            policy_cleaned = ' '.join(policy_cleaned.split())
            match = policy_type_near_policy_category(text_cleaned, policy_cleaned)
            print(f"Policy type '{policy_cleaned}' -> {match}")
            return match

        kw3_cleaned = re.sub(r'[:\()[\]]', ' ', kw3)
        kw3_cleaned = ' '.join(kw3_cleaned.split())
        match = kw3_cleaned in text_cleaned
        print(f"Keyword '{kw3_cleaned}' -> {match}")
        return match

    df3 = df2[df2.apply(check_keywords_3, axis=1)]
    print(f"STEP 3 RESULT ROWS: {len(df3)}")

    if df3.empty:
        return None

    row = df3.iloc[0]
    print("✅ MANIPAL POLICY SELECTED")

    category_keywords = str(row['Category Keywords']).lower()
    if "based on insured detail" in category_keywords:
        category = "INDIVIDUAL" if insured_count == 1 else "MULTI-INDIVIDUAL"
    else:
        category = str(row['Category']).upper()
        if "INDIVIDUAL" in category and insured_count > 1:
            category = "MULTI INDIVIDUAL"

    return {
        "Product": row['Product'],
        "Category": category,
        "subCategory": row['Risk Category '],
        "ProposalType": row['POLICY TYPE']
    }
def extract_niva_policy_details(extracted_text, company_df, insured_count):
    print("\n===== NIVA POLICY EXTRACTION START =====")

    import re
    text_lower = extracted_text.lower()
    text_cleaned = re.sub(r'[:\()[\]]', ' ', text_lower)
    text_cleaned = ' '.join(text_cleaned.split())
    text_first_page = text_cleaned[:800]

    # ---------- STEP 1 ----------
    print("\n--- STEP 1 : CATEGORY KEYWORDS ---")

    def check_category_keywords(row):
        keyword = str(row['Category Keywords']).lower().strip()
        print(f"Category keyword '{keyword}'")

        if "plan opted" in keyword or "policy type" in keyword:
            floater = str(row['Floater']).lower().strip()
            floater_cleaned = re.sub(r'[:\()[\]]', ' ', floater)
            floater_cleaned = ' '.join(floater_cleaned.split())
            match = floater_cleaned in text_cleaned
            print(f"Floater '{floater_cleaned}' -> {match}")
            return match
        if "based on insured member" in keyword:
            print("✓ Based on insured detail -> INCLUDED")
            return True
        keyword_cleaned = re.sub(r'[:\()[\]]', ' ', keyword)
        keyword_cleaned = ' '.join(keyword_cleaned.split())
        match = keyword_cleaned in text_cleaned
        print(f"Keyword '{keyword_cleaned}' -> {match}")
        return match

    df1 = company_df[company_df.apply(check_category_keywords, axis=1)]
    print(f"STEP 1 RESULT ROWS: {len(df1)}")

    if df1.empty:
        return None

    # ---------- STEP 2 ----------
    print("\n--- STEP 2 : PRODUCT KEYWORDS ---")

    def check_product_keywords(row):
        keyword = str(row['Product / Risk Category - Keywords 2']).lower().strip()
        keyword_cleaned = re.sub(r'[:\()[\]]', ' ', keyword)
        keyword_cleaned = ' '.join(keyword_cleaned.split())
        match = keyword_cleaned in text_cleaned
        print(f"Product keyword '{keyword_cleaned}' -> {match}")
        return match

    df2 = df1[df1.apply(check_product_keywords, axis=1)]
    print(f"STEP 2 RESULT ROWS: {len(df2)}")

    if df2.empty:
        return None

    # ---------- STEP 3 ----------
    print("\n--- STEP 3 : KEYWORDS 3 ---")

    def check_keywords_3(row):
        print(row)
        kw3 = str(row['Keywords 3']).lower().strip()
        policy_type = str(row['POLICY TYPE']).lower().strip()

        if not kw3:
            print("Keywords 3 blank -> INCLUDED")
            return True

        if "metion in first line on 1t page of policy" in kw3:
            policy_cleaned = re.sub(r'[:\()[\]]', ' ', policy_type)
            policy_cleaned = ' '.join(policy_cleaned.split())
            
            # Create a regex pattern that matches the policy word and common variations
            # \b ensures word boundaries (no partial matches)
            # (?:word|word\w*)? matches the base word or word + suffix
            pattern = r'\b' + re.escape(policy_cleaned) + r'\w*\b'
            print(pattern)
            match = bool(re.search(pattern, text_first_page, re.IGNORECASE))
            print(f"Policy type '{policy_cleaned}' in first page -> {match}")
            if not match and policy_cleaned.lower() == "fresh":
                # Check if neither "renew" nor "port" variations exist in first page
                renew_pattern = r'\brenew\w*\b'
                port_pattern = r'\bport\w*\b'
                
                has_renew = bool(re.search(renew_pattern, text_first_page, re.IGNORECASE))
                has_port = bool(re.search(port_pattern, text_first_page, re.IGNORECASE))
                
                match = not (has_renew or has_port)
                print(f"Fresh policy check - has_renew: {has_renew}, has_port: {has_port} -> {match}")
            
        return match

        kw3_cleaned = re.sub(r'[:\()[\]]', ' ', kw3)
        kw3_cleaned = ' '.join(kw3_cleaned.split())
        match = kw3_cleaned in text_cleaned
        print(f"Keyword '{kw3_cleaned}' -> {match}")
        return match

    df3 = df2[df2.apply(check_keywords_3, axis=1)]
    print(f"STEP 3 RESULT ROWS: {len(df3)}")

    if df3.empty:
        return None

    row = df3.iloc[0]
    print("✅ NIVA POLICY SELECTED")
    category_keywords = str(row['Category Keywords']).lower()
    if "based on insured member" in category_keywords:
        category = "INDIVIDUAL" if insured_count == 1 else "MULTI-INDIVIDUAL"

    floater_val = str(row['Floater']).lower()
    if "floater" in floater_val:
        category = "FLOATER"
    elif "individual" in floater_val:
        category = "INDIVIDUAL"
    elif "multi" in floater_val:
        category = "MULTI-INDIVIDUAL"
    else:
        category = str(row['Category']).upper()
    


    return {
        "Product": row['Product'],
        "Category": category,
        "subCategory": row['Risk Category '],
        "ProposalType": row['POLICY TYPE']
    }
