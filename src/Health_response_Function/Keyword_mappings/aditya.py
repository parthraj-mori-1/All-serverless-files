def extract_aditya_policy_details(extracted_text, company_df, insured_count, plan_name, product_name):
    print("\n===== ADITYA POLICY EXTRACTION START =====")

    import re
    import pandas as pd

    text_lower = extracted_text.lower()
    text_cleaned = re.sub(r'[:\()[\]]', ' ', text_lower)
    text_cleaned = ' '.join(text_cleaned.split())

    # ---------- STEP 1 : CATEGORY ----------
    print("\n--- STEP 1 : CATEGORY ---")

    def check_category(row):
        keyword = str(row['Category Keywords']).lower().strip()
        print(f"Checking category keyword '{keyword}'")

        keyword_cleaned = re.sub(r'[:\()[\]]', ' ', keyword)
        keyword_cleaned = ' '.join(keyword_cleaned.split())

        match = keyword_cleaned in text_cleaned
        print(f"Category keyword match -> {match}")
        return match

    df1 = company_df[company_df.apply(check_category, axis=1)]
    print(f"STEP 1 RESULT ROWS: {len(df1)}")

    if df1.empty:
        return None

    # ---------- STEP 2 : RISK CATEGORY ----------
    print("\n--- STEP 2 : RISK CATEGORY ---")

    def check_risk_category(row):
        risk = str(row['Risk Category ']).lower().strip()
        kw2 = str(row['Product / Risk Category - Keywords 2']).lower().strip()

        # Clean risk
        risk_cleaned = re.sub(r'\[.*?\]', '', risk)
        risk_cleaned = re.sub(r'[:\()[\]]', ' ', risk_cleaned)
        risk_cleaned = ' '.join(risk_cleaned.split())

        # ---------- refer plan & product name ----------
        if "refer plan & product name" in kw2:

            # Remove the refer text part
            keyword_cleaned = re.sub(
                r"\[\s*refer\s*plan\s*&\s*product\s*name\s*\]",
                "",
                kw2,
                flags=re.IGNORECASE
            )

            keyword_cleaned = re.sub(r'[:\()[\]]', ' ', keyword_cleaned)
            keyword_cleaned = ' '.join(keyword_cleaned.split()).lower()

            # Clean LLM values
            product_name_clean = str(product_name).lower().strip()
            plan_name_clean = str(plan_name).lower().strip()

            product_match = False
            plan_match = False

            # Check if LLM extracted names exist inside keyword text
            if product_name_clean and product_name_clean in keyword_cleaned:
                product_match = True

            if plan_name_clean and plan_name_clean in keyword_cleaned:
                plan_match = True

            print(f"Product match={product_match}, Plan match={plan_match}")

            return product_match and plan_match


        # ---------- refer plan name only ----------
        if "refer plan name" in kw2:
            keyword_cleaned = re.sub(r"\[\s*refer\s*plan\s*name\s*\]","",kw2,flags=re.IGNORECASE)

            # normalize keyword
            keyword_cleaned = re.sub(r'[:\()[\]]', ' ', keyword_cleaned)
            keyword_cleaned = ' '.join(keyword_cleaned.split()).lower() 
            print(f"Refer plan name logic -> {keyword_cleaned}")

            for m in re.finditer(r'plan\s*name', text_cleaned):
                chunk = text_cleaned[m.start(): m.start() + 50]
                if keyword_cleaned in chunk:
                    return True

            return False

        if "refer product only" in kw2:
            keyword_cleaned = re.sub(r"\[\s*refer\s*product\s*only\s*\]","",kw2,flags=re.IGNORECASE)

            # normalize keyword
            keyword_cleaned = re.sub(r'[:\()[\]]', ' ', keyword_cleaned)
            keyword_cleaned = ' '.join(keyword_cleaned.split()).lower() 
            print(f"Refer product logic -> {keyword_cleaned}")

            for m in re.finditer(r'product\s*name', text_cleaned):
                chunk = text_cleaned[m.start(): m.start() + 50]
                if keyword_cleaned in chunk:
                    return True

            return False

        # ---------- fallback ----------
        match = kw2 in text_cleaned
        print(f"Direct risk match '{risk_cleaned}' -> {match}")
        return match


    df2 = df1[df1.apply(check_risk_category, axis=1)]
    print(f"STEP 2 RESULT ROWS: {len(df2)}")

    if df2.empty:
        return None

    # ---------- STEP 3 : POLICY CATEGORY ----------
    print("\n--- STEP 3 : POLICY CATEGORY ---")

    def check_keywords_3(row):
        kw3 = str(row['Keywords 3']).lower().strip()
        policy_type = str(row['POLICY TYPE']).lower().strip()

        if "policy category" not in kw3:
            print("Keywords 3 not applicable -> INCLUDED")
            return True
        if policy_type == "fresh":
            variations = ["fresh", "new"]
        elif policy_type == "renewal" or "renewal & migration":
            variations = ["renewal", "migration"]
        else:
            variations = [policy_type]
        for m in re.finditer(r'policy\s*category', text_cleaned):
            start = max(0, m.start() - 40)
            end = min(len(text_cleaned), m.end() + 40)
            chunk = text_cleaned[start:end]

            print(f"Policy category chunk: {chunk}")

            # Check if any variation is found in chunk
            for variation in variations:
                pattern = rf"\b{re.escape(variation)}\b"
                if re.search(pattern, chunk):
                    return True

        print(f"✗ Policy type '{policy_type}' not matched")
        return False

    df3 = df2[df2.apply(check_keywords_3, axis=1)]
    print(f"STEP 3 RESULT ROWS: {len(df3)}")

    if df3.empty:
        return None

    # ---------- FINAL ----------
    row = df3.iloc[0]
    print("✅ ADITYA POLICY SELECTED")
    row_category = str(row['Category']).upper()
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
