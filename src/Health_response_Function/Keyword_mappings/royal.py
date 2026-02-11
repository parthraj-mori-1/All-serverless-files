def extract_royal_policy_details(extracted_text, company_df, insured_count):
    print("\n===== ROYAL POLICY EXTRACTION START =====")

    import re
    import pandas as pd

    text_lower = extracted_text.lower()
    text_cleaned = re.sub(r'[:\()[\]]', ' ', text_lower)
    text_cleaned = ' '.join(text_cleaned.split())
    first_page_cleaned=text_cleaned[:8000]

    # ---------- STEP 1 : CATEGORY ----------
    print("\n--- STEP 1 : CATEGORY ---")

    def check_category(row):
        keyword = str(row['Category Keywords']).lower().strip()
        category = str(row['Category']).lower().strip()

        print(f"\nCategory keyword: '{keyword}' | Category: '{category}'")

        # Case 1: based on insured member → always include
        if "based on insured member" in keyword:
            print("✓ Based on insured member -> INCLUDED")
            return True

        # Case 2: mention in plan → search category in text
        if "mention in plan" in keyword:
            match = category in text_cleaned
            print(f"Category '{category}' in plan -> {match}")
            return match

        # Case 3: cover type individual / floater
        if "cover type" in keyword:
            for m in re.finditer(r"cover\s*type", text_cleaned):
                start = max(0, m.start() - 40)
                end = min(len(text_cleaned), m.end() + 40)
                chunk = text_cleaned[start:end]
                print(f"Window near 'type of policy': {chunk}")
                if category in chunk:
                    return True
            return False

        # Fallback
        keyword_cleaned = re.sub(r'[:\()[\]]', ' ', keyword)
        keyword_cleaned = ' '.join(keyword_cleaned.split())
        match = keyword_cleaned in text_cleaned
        print(f"Keyword '{keyword_cleaned}' -> {match}")
        return match

    df1 = company_df[company_df.apply(check_category, axis=1)]
    print(f"STEP 1 RESULT ROWS: {len(df1)}")

    if df1.empty:
        return None

    # ---------- STEP 2 : RISK CATEGORY ----------
    print("\n--- STEP 2 : RISK CATEGORY ---")

    def check_risk_category(row):
        risk = str(row['Risk Category ']).lower().strip()
        kw2 = str(row['Product / Risk Category - Keywords 2']).lower()

        # Clean
        risk_cleaned = re.sub(r'\[.*?\]', '', risk)
        risk_cleaned = re.sub(r'[:\()[\]]', ' ', risk_cleaned)
        risk_cleaned = ' '.join(risk_cleaned.split())

        tokens = risk_cleaned.split()

        # ---------- refer plan & product name ----------
        if "product & plan name" in kw2:
            print(f"Refer plan & product logic -> {risk_cleaned}")

            product_part = " ".join(tokens[:-1])
            plan_part = tokens[-1]

            product_match = False
            plan_match = False

            for m in re.finditer(r'product\s*name', text_cleaned):
                chunk = text_cleaned[m.start(): m.start() + 80]
                if product_part in chunk:
                    product_match = True

            for m in re.finditer(r'plan\s*name|plan', text_cleaned):
                chunk = text_cleaned[m.start(): m.start() + 50]
                if plan_part in chunk:
                    plan_match = True

            print(f"Product match={product_match}, Plan match={plan_match}")
            return product_match and plan_match

        # ---------- refer plan name only ----------
        if "refer product name" in kw2:
            risk_cleaned = re.sub(r'\[.*?\]', '', kw2)
            risk_cleaned = re.sub(r'[:\()[\]]', ' ', risk_cleaned)
            risk_cleaned = ' '.join(risk_cleaned.split())

            
            # build multiline-safe pattern
            pattern = r"\s*".join(map(re.escape, risk_cleaned.split()))
            match = re.search(pattern, text_cleaned) is not None
            return match

        # ---------- fallback ----------
        match = risk_cleaned in text_cleaned
        print(f"Direct risk match '{risk_cleaned}' -> {match}")
        return match


    df2 = df1[df1.apply(check_risk_category, axis=1)]
    print(f"STEP 2 RESULT ROWS: {len(df2)}")

    if df2.empty:
        return None

    # ---------- STEP 3 : KEYWORDS 3 ----------
    print("\n--- STEP 3 : KEYWORDS 3 ---")

    def check_keywords_3(row):
        kw3 = str(row['Keywords 3']).lower().strip()

        if not kw3 or kw3 == "nan":
            print("Keywords 3 blank -> INCLUDED")
            return True

        # mentioning in first page as <specific phrase>
        if "mentioning in first page as" in kw3:
            # split AFTER 'as'
            phrase = kw3.split("as", 1)[1].strip()

            phrase_cleaned = re.sub(r'[:\()[\]]', ' ', phrase)
            phrase_cleaned = ' '.join(phrase_cleaned.split())

            match = phrase_cleaned in first_page_cleaned
            print(f"First page phrase '{phrase_cleaned}' -> {match}")
            return match

        # fallback
        kw3_cleaned = re.sub(r'[:\()[\]]', ' ', kw3)
        kw3_cleaned = ' '.join(kw3_cleaned.split())
        match = kw3_cleaned in text_cleaned
        print(f"Keyword '{kw3_cleaned}' -> {match}")
        return match


    df3 = df2[df2.apply(check_keywords_3, axis=1)]
    print(f"STEP 3 RESULT ROWS: {len(df3)}")

    if df3.empty:
        return None

    # ---------- FINAL RESOLUTION ----------
    row = df3.iloc[0]
    print("✅ ROYAL POLICY SELECTED")

    # Resolve category for "based on insured member"
    category_keywords = str(row['Category Keywords']).lower()
    if "based on insured member" in category_keywords:
        category = "INDIVIDUAL" if insured_count == 1 else "FLOATER"
    else:
        category = str(row['Category']).upper()

    return {
        "Product": row['Product'],
        "Category": category,
        "subCategory": row['Risk Category '],
        "ProposalType": row['POLICY TYPE']
    }
