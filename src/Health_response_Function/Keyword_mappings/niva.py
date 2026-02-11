import pandas as pd
import re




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

            floater = str(row['Category']).lower().strip()
            floater_cleaned = re.sub(r'[:\()[\]]', ' ', floater)
            floater_cleaned = ' '.join(floater_cleaned.split())
            if floater_cleaned in ["multi individual", "multi-individual"]:
                floater_cleaned = "individual"
            
            # use the keyword itself as anchor
            anchor = "plan opted" if "plan opted" in keyword else "policy type"

            for m in re.finditer(anchor.replace(" ", r"\s*"), text_cleaned):
                start = max(0, m.start() - 40)
                end = min(len(text_cleaned), m.end() + 40)
                chunk = text_cleaned[start:end]
                if floater_cleaned in chunk:
                    print(f"Floater '{floater_cleaned}' -> True")
                    return True

            print(f"Floater '{floater_cleaned}' -> False")
            return False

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
            
            if match:
                return True

            if policy_cleaned == "fresh":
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


    return {
        "Product": row['Product'],
        "Category": category,
        "subCategory": row['Risk Category '],
        "ProposalType": row['POLICY TYPE']
    }
