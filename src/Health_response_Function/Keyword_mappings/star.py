def extract_star_policy_details(extracted_text, company_df, insured_count):
    print("\n===== STAR POLICY EXTRACTION START =====")

    import re
    import pandas as pd

    text_lower = extracted_text.lower()
    text_cleaned = re.sub(r'[:\()[\]]', ' ', text_lower)
    text_cleaned = ' '.join(text_cleaned.split())

    # keep chunk large enough to include first page tables
    first_page_cleaned = text_cleaned[:1200]

    # ---------- STEP 1 : CATEGORY ----------
    print("\n--- STEP 1 : CATEGORY ---")

    def check_category(row):
        keyword = str(row['Category Keywords']).lower().strip()
        category = str(row['Category']).lower().strip()

        print(f"\nCategory keyword: '{keyword}' | Category: '{category}'")

        # Case 1: BASED ON INSURED DETAILS → always true
        if "based on insured details" in keyword:
            print("✓ Based on insured details -> INCLUDED")
            return True

        # Case 2: mention in plan → search category in FULL TEXT
        if "mention in plan" in keyword:
            match = category in text_cleaned
            print(f"Category '{category}' in full text -> {match}")
            return match

        # Case 3: policy type → search category near policy category chunk
        if "policy type" in keyword:
            for m in re.finditer(r"policy\s*type", text_cleaned):
                chunk = text_cleaned[m.start(): m.start() + 300]
                print(f"Policy category chunk: {chunk}")
                if category in ["multi individual", "multi-individual","multi - individual"]:
                    category = "individual"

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

    # ---------- STEP 2 : PRODUCT / RISK CATEGORY ----------
    print("\n--- STEP 2 : RISK CATEGORY ---")

    def check_risk_category(row):
        risk = str(row['Product / Risk Category - Keywords 2']).lower().strip()

        # remove bracket instructions
        risk_cleaned = re.sub(r'\[.*?\]', '', risk)
        risk_cleaned = re.sub(r'[:\()[\]]', ' ', risk_cleaned)
        risk_cleaned = ' '.join(risk_cleaned.split())

        print(f"Risk keyword cleaned: '{risk_cleaned}'")

        # direct match anywhere (plan name / product+plan both handled)
        match = risk_cleaned in text_cleaned
        print(f"Risk match -> {match}")
        return match

    df2 = df1[df1.apply(check_risk_category, axis=1)]
    print(f"STEP 2 RESULT ROWS: {len(df2)}")

    if df2.empty:
        return None

    # ---------- STEP 3 : KEYWORDS 3 ----------
    print("\n--- STEP 3 : KEYWORDS 3 ---")

    def check_keywords_3(row):
        kw3 = str(row['Keywords 3']).lower().strip()
        policy_type = str(row['POLICY TYPE']).lower().strip()

        if not kw3 or kw3 == "nan":
            print("Keywords 3 blank -> INCLUDED")
            return True

        # Case: Policy Category
        if "policy category" in kw3:
            for m in re.finditer(r"policy\s*category", text_cleaned):
                chunk = text_cleaned[m.start(): m.start() + 300]
                print(f"Policy category chunk: {chunk}")

                # fresh / new handling
                if policy_type == "fresh":
                    if re.search(r"\b(fresh|new)\b", chunk):

                        prev = re.search(
                            r"previous\s*policy\s*(no|number)[^\d]{0,30}([0-9]{4,})",
                            text_cleaned,
                            re.IGNORECASE
                        )

                        if prev:
                            row['POLICY TYPE'] = "Port"
                            print("Fresh upgraded to PORTABILITY")
                        else:
                            row['POLICY TYPE'] = "Fresh"

                        return True

                # non-fresh simple match
                if policy_type in chunk:
                    return True

            return False

        # fallback
        kw3_cleaned = re.sub(r'[:\()[\]]', ' ', kw3)
        kw3_cleaned = ' '.join(kw3_cleaned.split())
        match = kw3_cleaned in text_cleaned
        print(f"Fallback keyword '{kw3_cleaned}' -> {match}")
        return match

    df3 = df2[df2.apply(check_keywords_3, axis=1)]
    print(f"STEP 3 RESULT ROWS: {len(df3)}")

    if df3.empty:
        return None

    # ---------- FINAL RESOLUTION ----------
    row = df3.iloc[0]
    print("✅ STAR POLICY SELECTED")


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
        "ProposalType": row['POLICY TYPE']
    }
