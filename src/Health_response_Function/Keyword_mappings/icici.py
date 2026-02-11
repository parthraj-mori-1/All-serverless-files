def extract_icici_policy_details(extracted_text, company_df, insured_count):
    print("\n===== ICICI POLICY EXTRACTION START =====")

    import re
    import pandas as pd

    text_lower = extracted_text.lower()
    text_cleaned = re.sub(r'[:\()[\]]', ' ', text_lower)
    text_cleaned = ' '.join(text_cleaned.split())

    first_page_cleaned = text_cleaned[:1200]

    # ---------- STEP 1 : CATEGORY ----------
    print("\n--- STEP 1 : CATEGORY ---")

    def check_category(row):
        keyword = str(row['Category Keywords']).lower().strip()
        category = str(row['Category']).lower().strip()
        if category in ["multi individual", "multi-individual","multi - individual"]:
            category = "individual"


        print(f"\nCategory keyword: '{keyword}' | Category: '{category}'")

        # Case 1: BASED ON INSURED DETAIL → always include
        if "based on insured detail" in keyword:
            print("✓ Based on insured detail -> INCLUDED")
            return True

        # Case 2: Policy Type Individual / Floater
        if "policy type" in keyword:
            for m in re.finditer(r"policy\s*type", text_cleaned):
                chunk = text_cleaned[m.start(): m.start() + 300]
                print(f"Policy type chunk: {chunk}")
                if category in chunk:
                    return True
            return False

        # fallback
        keyword_cleaned = re.sub(r'[:\()[\]]', ' ', keyword)
        keyword_cleaned = ' '.join(keyword_cleaned.split())
        match = keyword_cleaned in text_cleaned
        print(f"Fallback keyword '{keyword_cleaned}' -> {match}")
        return match

    df1 = company_df[company_df.apply(check_category, axis=1)]
    print(f"STEP 1 RESULT ROWS: {len(df1)}")

    if df1.empty:
        return None

    # ---------- STEP 2 : RISK CATEGORY ----------
    print("\n--- STEP 2 : RISK CATEGORY ---")

    def check_risk_category(row):
        risk = str(row['Product / Risk Category - Keywords 2']).lower().strip()

        risk_cleaned = re.sub(r'\[.*?\]', '', risk)
        risk_cleaned = re.sub(r'[:\()[\]]', ' ', risk_cleaned)
        risk_cleaned = ' '.join(risk_cleaned.split())

        match = risk_cleaned in text_cleaned
        print(f"Risk keyword '{risk_cleaned}' -> {match}")
        return match

    df2 = df1[df1.apply(check_risk_category, axis=1)]
    print(f"STEP 2 RESULT ROWS: {len(df2)}")

    if df2.empty:
        return None

    # ---------- STEP 3 : KEYWORDS 3 ----------
    print("\n--- STEP 3 : KEYWORDS 3 ---")

    def check_keywords_3(row):
        kw3 = str(row['Keywords 3']).lower().strip()

        # blank keywords → included but NOT a real match
        if not kw3 or kw3 == "nan":
            print("Keywords 3 blank -> INCLUDED (low priority)")
            return True, False

        # ---------- PREVIOUS POLICY LOGIC ----------
        if "previous policy" in kw3:
            for m in re.finditer(r"previous\s*policy", text_cleaned):
                chunk = text_cleaned[m.end(): m.end() + 200]
                print(f"Previous policy chunk: {chunk}")

                # 🔴 PORT has highest priority
                if re.search(r"portability\s*details", text_cleaned):
                    row['POLICY TYPE'] = "PORT"
                    print("Portability details found → PORT")
                    return True, True

                # 🔹 Check if number exists
                number_match = re.search(
                    r"(?!not\s+applicable|na\b|n/a\b)"
                    r"(?=[a-zA-Z0-9\/\-]*\d)[a-zA-Z0-9\/\-]{4,}",
                    chunk,
                    re.IGNORECASE
                )

                if number_match:
                    print("Previous policy number found")
                    return True, True

                if "not mention" in kw3:
                    print("Previous policy header but NO number → MATCH")
                    return True, True

            return False, False

        # ---------- FALLBACK DIRECT MATCH ----------
        kw3_cleaned = re.sub(r'[:\()[\]]', ' ', kw3)
        kw3_cleaned = ' '.join(kw3_cleaned.split())

        if kw3_cleaned in text_cleaned:
            print(f"Keyword '{kw3_cleaned}' matched directly")
            return True, True

        return False, False


    df2[['__include__', '__kw3_matched__']] = df2.apply(
        lambda r: pd.Series(check_keywords_3(r)),
        axis=1
    )

    df3 = df2[df2['__include__']]
    print(f"STEP 3 RESULT ROWS: {len(df3)}")

    if df3.empty:
        return None

    # Priority:
    # 1️⃣ Real keyword match
    # 2️⃣ POLICY TYPE priority
    priority_map = {'PORT': 3, 'RENEW': 2, 'FRESH': 1}
    df3['__policy_rank__'] = df3['POLICY TYPE'].map(priority_map).fillna(0)

    df3 = df3.sort_values(
        by=['__kw3_matched__', '__policy_rank__'],
        ascending=[False, False]
    )

    row = df3.iloc[0]
    print("✅ ICICI POLICY SELECTED")
    #print(row)

    # resolve based on insured detail
    category_keywords = str(row['Category Keywords']).lower()
    row_category = str(row['Category']).upper()

    if "based on insured detail" in category_keywords:

        if insured_count == 1:
            category = "INDIVIDUAL"

        elif insured_count > 1:
            # If sheet row itself is already FLOATER or MULTI, trust it
            if row_category in ["FLOATER", "MULTI INDIVIDUAL","MULTI-INDIVIDUAL"]:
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
        "ProposalType": row['POLICY TYPE']
    }
