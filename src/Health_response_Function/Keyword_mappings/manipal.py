import pandas as pd
import re


def policy_type_near_policy_category(text, policy_type, window=60):
    """
    Returns:
      (match: bool, resolved_policy_type: str or None)
    """
    if not policy_type:
        return False, None

    text = text.lower()
    policy_type = policy_type.lower()

    for m in re.finditer(r"policy\s*category", text):
        start = max(0, m.start() - window)
        end = min(len(text), m.end() + window)
        chunk = text[start:end]

        if policy_type == "fresh":
            if re.search(r"portable\s*case\s*(?:\:)?\s*yes", chunk):
                return True, "port"
            if "fresh" in chunk:
                return True, "fresh"
        else:
            if policy_type in chunk:
                return True, policy_type

    return False, None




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
    resolved_policy_type = None
    def check_keywords_3(row):
        nonlocal resolved_policy_type
        kw3 = str(row['Keywords 3']).lower().strip()
        policy_type = str(row['POLICY TYPE']).lower().strip()

        if not kw3:
            print("Keywords 3 blank -> INCLUDED")
            return True

        if "policy category" in kw3:
            policy_cleaned = re.sub(r'[:\()[\]]', ' ', policy_type)
            policy_cleaned = ' '.join(policy_cleaned.split())
            match, resolved = policy_type_near_policy_category(text_cleaned, policy_cleaned)
            if match and resolved == "port":
                resolved_policy_type = "Port"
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
        # Resolve category finally
    category_keywords = str(row['Category Keywords']).lower()
    row_category = str(row['Category']).upper()

    if "based on insured details" in category_keywords:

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

    return {
        "Product": row['Product'],
        "Category": category,
        "subCategory": row['Risk Category '],
        "ProposalType": resolved_policy_type or row['POLICY TYPE']
    }

