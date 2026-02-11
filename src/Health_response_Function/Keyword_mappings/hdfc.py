def extract_hdfc_policy_details(extracted_text, company_df, insured_count):
    print("\n===== HDFC POLICY EXTRACTION START =====")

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

        # Case 1: BASED ON INSURED DETAIL
        if "based on insured detail" in keyword:
            print("✓ Based on insured detail -> INCLUDED")
            return True

        # Case 2: MENTION IN PLAN
        if "mention in plan" in keyword:
            match = category in text_cleaned
            print(f"Category '{category}' in plan -> {match}")
            return match

        # Case 3: Policy Type
        if "policy type" in keyword:
            for m in re.finditer(r"policy\s*type", text_cleaned):
                chunk = text_cleaned[m.start(): m.start() + 300]
                print(f"Policy type chunk: {chunk}")
                if category in chunk:
                    return True
            return False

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
        risk = str(row['Product / Risk Category - Keywords 2']).lower().strip()
        risk_cat = str(row['Risk Category ']).lower().strip()
        
        # Case: [refer plan name]
        if "refer plan name" in risk:
            base_risk = re.sub(r'\[.*?\]', '', risk).strip()
            print(f"Base risk (before bracket): {base_risk}")

            if base_risk not in text_cleaned:
                return False

            for m in re.finditer(r"plan\s*name|plan", text_cleaned):
                plan_type = risk_cat.split()[-1] if risk_cat else ""
                print(f"Plan type extracted: {plan_type}")
                chunk = text_cleaned[m.start(): m.start() + 300]
                print(f"Plan chunk: {chunk}")
                if plan_type in chunk:
                    return True
            return False

        # Direct match
        risk_cleaned = re.sub(r'[:\()[\]]', ' ', risk)
        risk_cleaned = ' '.join(risk_cleaned.split())
        match = risk_cleaned in text_cleaned
        print(f"Risk '{risk_cleaned}' -> {match}")
        return match

    df2 = df1[df1.apply(check_risk_category, axis=1)]
    print(f"STEP 2 RESULT ROWS: {len(df2)}")

    if df2.empty:
        return None

    # ---------- STEP 3 : KEYWORDS 3 ----------
    print("\n--- STEP 3 : KEYWORDS 3 ---")

    def check_keywords_3(row):
        kw3 = str(row['Keywords 3']).lower().strip()
        row['__kw3_matched__'] = False
        if not kw3 or kw3 == "nan":
            print("Keywords 3 blank -> INCLUDED")
            return True

        if "previous policy" in kw3:
            print("previous chck")
            for m in re.finditer(r"previous\s*policy", text_cleaned):
                # take text AFTER the header
                chunk = text_cleaned[m.end()-15: m.end() + 200]
                print(f"Previous policy chunk: {chunk}")

                # 1️⃣ check policy number FIRST
                number_match = re.search(
    r"previous\s+policy\s*(?:no\.?|number\.?)?\s*[:\-]?\s*"
    r"(?!not\s+applicable|na\b|n/a\b)"
    r"([a-zA-Z0-9\/\-]*\d[a-zA-Z0-9\/\-]*)",
    chunk,
    re.IGNORECASE
)

                if number_match:
                    # now decide renew vs port
                    renew_match = re.search(r"\b(renew|renewal|renewed|yes)\b", chunk)

                    if renew_match:
                        row['POLICY TYPE'] = "RENEW"
                        print("Policy number + renewal keyword → RENEW")
                    else:
                        row['POLICY TYPE'] = "PORT"
                        print("Policy number but no renewal keyword → PORT")
                    row['__kw3_matched__'] = True
                    return True
            return False

        # Fallback
        kw3_cleaned = re.sub(r'[:\()[\]]', ' ', kw3)
        kw3_cleaned = ' '.join(kw3_cleaned.split())
        if kw3_cleaned in text_cleaned:
            row['__kw3_matched__'] = True
            return True

        return False
        
    df2["__kw3_matched__"] = df2.apply(check_keywords_3, axis=1)
    df3 = df2[df2["__kw3_matched__"]]
    print(f"STEP 3 RESULT ROWS: {len(df3)}")

    if df3.empty:
        return None

    # ---------- FINAL RESOLUTION ----------
  # Prefer rows with actual keyword-3 match
    df3 = df3.sort_values(by=['__kw3_matched__', 'POLICY TYPE'],ascending=[False, False])  # matched first, RENEW before FRESH)

    row = df3.iloc[0]
    print("✅ HDFC POLICY SELECTED")


    category_keywords = str(row['Category Keywords']).lower()
    row_category = str(row['Category']).upper()

    if "based on insured details" in category_keywords:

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
