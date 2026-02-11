import pandas as pd
import re

def policy_type_near_business_type(text, policy_type, window=40):
    """
    Check if policy_type appears within ±window chars of 'business type'.
    If policy_type is 'fresh', also checks for 'new'.
    """
    if not policy_type:
        return False

    text = text.lower()
    policy_type = policy_type.lower()
    
    # For 'fresh', also check 'new'
    if policy_type == "fresh":
        variations = ["fresh", "new"]
    else:
        variations = [policy_type]
    
    for m in re.finditer(r"business\s*type", text):
        start = max(0, m.start() - window)
        end = min(len(text), m.end() + window)
        chunk = text[start:end]
        
        # Check if any variation is found in chunk
        for variation in variations:
            pattern = rf"\b{re.escape(variation)}\b"
            if re.search(pattern, chunk):
                return True

    return False


def extract_reliance_policy_details(extracted_text, company_df, insured_count):
    print("\n===== RELIANCE POLICY EXTRACTION START =====")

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

        # if "[name of insurance product ]" in keyword:
        #     risk_cleaned = re.sub(r'[:\()[\]]', ' ', risk_category)
        #     risk_cleaned = ' '.join(risk_cleaned.split())
        #     match = risk_cleaned in text_cleaned
        #     print(f"Placeholder → Risk category '{risk_cleaned}' -> {match}")
        #     return match
        if "[name of insurance product ]" in keyword.lower():
        # remove the placeholder from keyword
            keyword_cleaned = re.sub(r"\[\s*name\s*of\s*insurance\s*product\s*\]","",keyword,flags=re.IGNORECASE)

            # normalize keyword
            keyword_cleaned = re.sub(r'[:\()[\]]', ' ', keyword_cleaned)
            keyword_cleaned = ' '.join(keyword_cleaned.split()).lower()
            match = keyword_cleaned in text_cleaned
            print(f"Placeholder removed → Keyword '{keyword_cleaned}' -> {match}")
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
        # Resolve category finally
    category_keywords = str(row['Category Keywords']).lower()
    row_category = str(row['Category']).upper()

    if "based on insured member" in category_keywords:

        if insured_count == 1:
            category = "INDIVIDUAL"

        elif insured_count > 1:
            # If sheet row itself is already FLOATER or MULTI, trust it
            if row_category in ["FLOATER", "MULTI INDIVIDUAL"]:
                category = row_category
            else:
                # fallback using text
                if "floater" in text_cleaned.lower():
                    category = "FLOATER"
                else:
                    category = "MULTI INDIVIDUAL"

    else:
        if row_category == "INDIVIDUAL" and insured_count > 1:
            category= "MULTI INDIVIDUAL"
        else:
            category = str(row['Category']).upper()
    policy_type = "Port" if str(row['POLICY TYPE']).strip().lower() == "rollover" else str(row['POLICY TYPE']).strip()


    print("✅ RELIANCE POLICY SELECTED")
    return {
        "Product": row['Product'],
        "Category": category,
        "subCategory": row['Risk Category '],
        "ProposalType": policy_type
    }
