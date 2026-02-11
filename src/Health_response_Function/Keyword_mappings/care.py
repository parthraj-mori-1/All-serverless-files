import pandas as pd
import re



def extract_care_policy_details(extracted_text, company_df, insured_count):
    print("\n===== CARE POLICY EXTRACTION START =====")
    text_lower = extracted_text.lower()

    print("Available columns:", company_df.columns.tolist())
    print("Text length:", len(text_lower))

    # ---------- STEP 1 ----------
    print("\n--- STEP 1 : Category Keywords ---")
    def check_category(val):
        kw = str(val).lower().strip() if pd.notna(val) else ""
        match = kw in text_lower if kw else False
        print(f"Category keyword '{kw}' -> {match}")
        return match

    df1 = company_df[company_df['Category Keywords'].apply(check_category)]
    print(f"Step 1 result rows: {len(df1)}")

    if df1.empty:
        print("❌ No category match")
        return None

    # ---------- STEP 2 ----------
    print("\n--- STEP 2 : Product Keywords ---")
    def check_product_keywords(val):
        kw = str(val).lower().strip() if pd.notna(val) else ""
        match = kw in text_lower if kw else False
        print(f"Product keyword '{kw}' -> {match}")
        return match

    df2 = df1[df1['Product / Risk Category - Keywords 2'].apply(check_product_keywords)]
    print(f"Step 2 result rows: {len(df2)}")

    if df2.empty:
        print("❌ No product keyword match")
        return None

    if len(df2) > 1:
        company_name = str(df2.iloc[0]['Ins co name']).lower().strip()
        print(f"Filtering company name matches: {company_name}")

        df2_filtered = df2[
            df2['Product / Risk Category - Keywords 2']
            .fillna("")
            .str.lower()
            .apply(lambda x: x != company_name)
        ]

        if not df2_filtered.empty:
            df2 = df2_filtered
            print("Company-name-only rows removed")

    # ---------- STEP 3 ----------
    print("\n--- STEP 3 : Keywords 3 ---")
    def check_keywords_3(val):
        kw = str(val).lower().strip() if pd.notna(val) else ""

        if not kw:
            print("Keywords 3 blank -> INCLUDED")
            return True

        if kw == "consider last year insurance com.":
            kw = "previous insurer details of the insured"

        match = kw in text_lower
        print(f"Keywords 3 '{kw}' -> {match}")
        return match

    df3 = df2[df2['Keywords 3'].apply(check_keywords_3)]
    print(f"Step 3 result rows: {len(df3)}")

    if df3.empty:
        print("❌ No Keywords 3 match")
        return None

    row = df3.iloc[0]
    category = str(row['Category']).upper()
    if "INDIVIDUAL" in category and insured_count > 1:
        category = "MULTI INDIVIDUAL"
    print("✅ CARE POLICY SELECTED")

    return {
        "Product": row['Product'],
        "Category": row['Category'],
        "subCategory": row['Risk Category '],
        "ProposalType": row['POLICY TYPE']
    }
