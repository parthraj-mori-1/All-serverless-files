import pandas as pd
import re

def policy_type_near_business_type(text, policy_type, window=40):
    """
    Check if policy_type appears within ±window chars of 'business type'.
    If policy_type is 'fresh', also checks for 'new'.
    """
    if not policy_type:
        return False

    text = text.lower()
    policy_type = policy_type.lower()
    
    # For 'fresh', also check 'new'
    if policy_type == "fresh":
        variations = ["fresh", "new"]
    else:
        variations = [policy_type]
    
    for m in re.finditer(r"business\s*type", text):
        start = max(0, m.start() - window)
        end = min(len(text), m.end() + window)
        chunk = text[start:end]
        
        # Check if any variation is found in chunk
        for variation in variations:
            pattern = rf"\b{re.escape(variation)}\b"
            if re.search(pattern, chunk):
                return True

    return False


def policy_type_near_policy_plan(text, risk_category, window=40):

    if not risk_category:
        return False

    text = text.lower()
    risk_category = risk_category.lower()


    keywords = [
        r"plan\s*name",
        r"plan\s*type",
        r"\bplan\b"
    ]

    for key in keywords:
        for m in re.finditer(key, text):
            start = max(0, m.start() - window)
            end = min(len(text), m.end() + window)
            chunk = text[start:end]

            print(f"\nChecking near '{key}':")
            print(chunk)

            if re.search(rf"\b{re.escape(risk_category)}\b", chunk):
                return True

    return False



def extract_liberty_policy_details(extracted_text, company_df, insured_count):
    print("\n===== LIBERTY POLICY EXTRACTION START =====")
    text_lower = extracted_text.lower()

    # ---------- STEP 1 ----------
    print("\n--- STEP 1 : Category Keywords ---")
    df1 = company_df[
        company_df['Category Keywords']
        .fillna("")
        .str.lower()
        .apply(lambda x: x in text_lower if x else False)
    ]

    print(f"Step 1 matched rows: {len(df1)}")
    if df1.empty:
        print("❌ No category match")
        return None

    # ---------- STEP 2 ----------
    print(f"=== STEP 2 - Product Keywords ===\n")
    
    step2_results = []
    
    for idx, row in df1.iterrows():
        keyword = str(row['Product / Risk Category - Keywords 2']).lower().strip() if pd.notna(row['Product / Risk Category - Keywords 2']) else ""
        risk_category = str(row['Risk Category ']).lower().strip() if pd.notna(row['Risk Category ']) else ""
        
        if not keyword:
            continue

        if "[refer plan name]" in keyword:
            parts = keyword.split("[refer plan name]")[0].strip()
            
            plan_name_part = parts
            # Remove common prefixes
            for prefix in ["secure health connect", "health connect supra", "liberty health connect", "liberty individual personal accident"]:
                if plan_name_part.startswith(prefix):
                    plan_name_part = prefix
                    break
            
            # Now match the extracted plan name OR risk category against text
            match_plan_name = plan_name_part in text_lower
            if match_plan_name:
                match = policy_type_near_policy_plan(text_lower, risk_category)
                print(risk_category)
                if match:
                    step2_results.append(idx)
                    print(f"  ✓ MATCH")
            else:
                print(f"  ✗ NO MATCH")
                
        else:
            # Direct keyword match
            match = keyword in text_lower
            print(f"Row {idx}: Direct keyword match '{keyword}' -> {match}")
            if match:
                step2_results.append(idx)
    
    df2 = df1.loc[step2_results] if step2_results else df1.iloc[0:0]
    
    if df2.empty:
        print("\nNo matches in Step 2")
        return None
    
    print(f"\nStep 2 Results: {len(df2)} rows matched\n")

    # ---------- STEP 3 ----------
    print("\n--- STEP 3 : Keywords 3 ---")
    step3_results = []

    for idx, row in df2.iterrows():
        kw3 = str(row['Keywords 3']).lower().strip()
        policy_type = str(row['POLICY TYPE']).lower().strip()

        if not kw3:
            print(f"Row {idx}: Keywords 3 blank -> INCLUDED")
            step3_results.append(idx)
            continue

        if "bussiness type" in kw3:
            match = policy_type_near_business_type(text_lower, policy_type)
            print(f"Policy type '{policy_type}' -> {match}")
            if match:
                step3_results.append(idx)
        else:
            match = kw3 in text_lower
            print(f"Keyword '{kw3}' -> {match}")
            if match:
                step3_results.append(idx)

    df3 = df2.loc[step3_results]
    print(f"Step 3 matched rows: {len(df3)}")

    if df3.empty:
        print("❌ No Keywords 3 match")
        return None

    row = df3.iloc[0]
    category = "MULTI INDIVIDUAL" if str(row['Category']).upper()=="INDIVIDUAL" and insured_count > 1 else "INDIVIDUAL"

    print("✅ LIBERTY POLICY SELECTED")
    return {
        "Product": row['Product'],
        "Category": category,
        "subCategory": row['Risk Category '],
        "ProposalType": row['POLICY TYPE']
    }
