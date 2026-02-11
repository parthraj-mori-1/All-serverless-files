def extract_iffco_policy_details(extracted_text, company_df, insured_count):
    print("\n===== IFFCO POLICY EXTRACTION START =====")

    import re
    import pandas as pd

    text_lower = extracted_text.lower()
    text_cleaned = re.sub(r'[:\()[\]]', ' ', text_lower)
    text_cleaned = ' '.join(text_cleaned.split())

    # ---------- STEP 1 : CATEGORY ----------
    print("\n--- STEP 1 : CATEGORY KEYWORDS ---")

    def check_category_keywords(row):
        keyword = str(row['Category Keywords']).lower().strip()
        category = str(row['Category']).lower().strip()
        if category =="multi individual":
            category = "individual"
        print(f"\nChecking category keyword: '{keyword}' | Category: '{category}'")

        # Case 1: "type of policy" → window check
        if "type of policy" in keyword:
            for m in re.finditer(r"type\s*of\s*policy", text_cleaned):
                start = max(0, m.start() - 40)
                end = min(len(text_cleaned), m.end() + 200)
                chunk = text_cleaned[start:end]
                print(f"Window near 'type of policy': {chunk}")
                if category in chunk:
                    return True
            return False

        # Case 2: "mention in plan" → direct category search
        if "mention in plan" in keyword:
            match = category in text_cleaned
            print(f"Direct category search '{category}' -> {match}")
            return match

        # Default fallback
        keyword_cleaned = re.sub(r'[:\()[\]]', ' ', keyword)
        keyword_cleaned = ' '.join(keyword_cleaned.split())
        match = keyword_cleaned in text_cleaned
        print(f"Keyword '{keyword_cleaned}' -> {match}")
        return match

    df1 = company_df[company_df.apply(check_category_keywords, axis=1)]
    print(f"STEP 1 RESULT ROWS: {len(df1)}")

    if df1.empty:
        return None

    # ---------- STEP 2 : RISK CATEGORY ----------
    print("\n--- STEP 2 : RISK CATEGORY ---")

    def check_risk_category(row):
        risk = str(row['Product / Risk Category - Keywords 2']).lower().strip()
        risk_cleaned = re.sub(r'[:\()[\]]', ' ', risk)
        risk_cleaned = ' '.join(risk_cleaned.split())
        match = risk_cleaned in text_cleaned
        print(f"Risk category '{risk_cleaned}' -> {match}")
        return match

    df2 = df1[df1.apply(check_risk_category, axis=1)]
    print(f"STEP 2 RESULT ROWS: {len(df2)}")

    if df2.empty:
        return None

    # ---------- STEP 3 : KEYWORDS 3 ----------
    print("\n--- STEP 3 : KEYWORDS 3 ---")

    POLICY_TYPES = ["fresh", "renewal", "portability", "migration"]

    def detect_policy_type_from_insured_section(raw_text):
        raw_text = raw_text.lower()
        hits = []

        for m in re.finditer(r"insured\s*details", raw_text):
            start = max(0, m.start() - 20)
            end = min(len(raw_text), m.end() + 1000)
            chunk = raw_text[start:end]

            print("\n[DEBUG] insured-details window:\n", chunk)

            for pt in POLICY_TYPES:
                hits.extend(re.findall(rf"\b{pt}\b", chunk))

        if not hits:
            return None

        return max(set(hits), key=hits.count)



    def check_keywords_3(row):
        kw3 = str(row['Keywords 3']).lower().strip()
        policy_type = str(row['POLICY TYPE']).lower().strip()

        # No keyword → rely on insured section detection
        if not kw3 or kw3 == "nan":
            detected = detect_policy_type_from_insured_section(extracted_text)
            print(f"Detected policy type (no kw3): {detected}")
            return detected == policy_type

        kw3_cleaned = re.sub(r'[:\()[\]]', ' ', kw3)
        kw3_cleaned = ' '.join(kw3_cleaned.split())

        # 1️⃣ Try existing header-based logic
        for m in re.finditer(re.escape(kw3_cleaned), text_cleaned):
            start = max(0, m.start())
            end = min(len(text_cleaned), m.end() + 120)
            chunk = text_cleaned[start:end]

            print(f"\nHeader chunk:\n{chunk}")

            # ❌ If chunk looks like a header, ignore it
            if "/" in chunk:
                print("Chunk looks like header → skipping")
                continue

            if policy_type in chunk:
                return True

        # 2️⃣ Fallback → insured section value-based detection
        detected = detect_policy_type_from_insured_section(extracted_text)
        print(f"Fallback detected policy type: {detected}")

        return detected == policy_type


    df3 = df2[df2.apply(check_keywords_3, axis=1)]
    print(f"STEP 3 RESULT ROWS: {len(df3)}")

    if df3.empty:
        return None

    # ---------- FINAL SELECTION ----------
    row = df3.iloc[0]
    print("✅ IFFCO POLICY SELECTED")


    category = str(row['Category']).upper()
    if category == "INDIVIDUAL" and insured_count > 1:
        category= "MULTI INDIVIDUAL"
    else:
        category = str(row['Category']).upper()

    return {
        "Product": row['Product'],
        "Category": category,
        "subCategory": row['Risk Category '],
        "ProposalType": row['POLICY TYPE']
    }
