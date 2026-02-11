def extract_bajaj_policy_details(extracted_text, company_df, insured_count):
    print("\n===== BAJAJ POLICY EXTRACTION START =====")

    import re
    import pandas as pd

    text_lower = extracted_text.lower()
    text_cleaned = re.sub(r'[:\()[\]]', ' ', text_lower)
    text_cleaned = ' '.join(text_cleaned.split())

    # ---------- STEP 1 : CATEGORY ----------
    print("\n--- STEP 1 : CATEGORY ---")

    def check_category(row):
        keyword = str(row['Category Keywords']).lower().strip()
        category = str(row['Category']).lower().strip()
        if category in ["multi individual", "multi-individual"]:
            category = "individual"


        print(f"\nCategory keyword: '{keyword}' | Category: '{category}'")

        # Case 1: based on insured member → include, resolve later
        if "based on insured member" in keyword:
            print("✓ Based on insured member -> INCLUDED")
            return True

        # Case 2: mention in plan → search category word
        if "mention in plan" in keyword:
            match = category in text_cleaned
            print(f"Category '{category}' in text -> {match}")
            return match

        # Fallback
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
        risk1 = str(row['Risk Category ']).lower().strip()
        risk = str(row['Product / Risk Category - Keywords 2']).lower()

        # Subplan logic
        if "refer sub plan" in risk:
            print(f"Subplan check")

            # anchor word
            anchor_match = re.search(r'sub plan', text_cleaned)
            if not anchor_match:
                return False

            start = max(0, anchor_match.start() - 60)
            end = min(len(text_cleaned), anchor_match.end() + 60)
            chunk = text_cleaned[start:end]

            # detect subplan keyword
            for subplan in ["gold", "silver", "platinum"]:
                if subplan in risk1 and subplan in chunk:
                    print(f"✓ Subplan '{subplan}' matched")
                    return True

            print("✗ Subplan not matched")
            return False

        # Normal risk category match
        match = risk in text_cleaned
        print(f"Risk category '{risk}' -> {match}")
        return match

    df2 = df1[df1.apply(check_risk_category, axis=1)]
    print(f"STEP 2 RESULT ROWS: {len(df2)}")

    if df2.empty:
        return None

    # ---------- STEP 3 : POLICY TYPE ----------
    print("\n--- STEP 3 : POLICY TYPE ---")

    resolved_policy_type = None

    def check_policy_type(row):
        nonlocal resolved_policy_type

        keyword = str(row['Keywords 3']).lower().strip()
        policy_type = str(row['POLICY TYPE']).upper().strip()

        if "on baises of previous policy" not in keyword:
            print("Policy keyword not applicable -> INCLUDED")
            return True

        # Search previous policy number
        m = re.search(r'previous\s*policy\s*no', text_cleaned)
        if not m:
            resolved_policy_type = "FRESH"
            print("No previous policy reference -> FRESH")
            return True

        start = max(0, m.start() - 40)
        end = min(len(text_cleaned), m.end() + 40)
        chunk = text_cleaned[start:end]

        print(f"Previous policy chunk: {chunk}")

        # Check NA
        if re.search(r'\bna\b|\bn\.a\b', chunk):
            resolved_policy_type = "FRESH"
            print("Previous policy = NA -> FRESH")
            return True

        # Policy number exists → check portability
        if re.search(r'transcript of portability form', text_cleaned):
            resolved_policy_type = "PORT"
            print("Portability found -> PORT")
        else:
            resolved_policy_type = "RENEWAL"
            print("No portability -> RENEWAL")

        return True

    df3 = df2[df2.apply(check_policy_type, axis=1)]
    print(f"STEP 3 RESULT ROWS: {len(df3)}")

    if df3.empty:
        return None

    # ---------- FINAL RESOLUTION ----------
    row = df3.iloc[0]
    print("✅ BAJAJ POLICY SELECTED")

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
        category = row_category

    return {
        "Product": row['Product'],
        "Category": category,
        "subCategory": row['Risk Category '],
        "ProposalType": resolved_policy_type or row['POLICY TYPE']
    }
