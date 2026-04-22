import re


def extract_salutation_and_clean_name(data_section):
    """
    Extracts salutation from customerName and moves it to clientSalutation.
    Also removes '*' and cleans spacing.
    """

    if not isinstance(data_section, dict):
        return data_section

    raw_name = data_section.get("customerName", "")
    if not isinstance(raw_name, str) or raw_name.strip() == "":
        return data_section

    # Patterns for salutations (case-insensitive)
    salutation_patterns = r"^(mr\.?|mrs\.?|miss\.?|ms\.?|m/s\.?|shri\.?|smt\.?)\b"

    # Clean leading/trailing stars
    name = raw_name.replace("*", "").strip()

    # Try to extract salutation
    sal_match = re.match(salutation_patterns, name, re.IGNORECASE)

    extracted_salutation = None
    if sal_match:
        extracted_salutation = sal_match.group(1).strip()

        # Standardize case: MR., Mrs., Miss, etc.
        extracted_salutation = extracted_salutation.upper().replace("MS.", "Ms.").replace("M/S.", "M/S")

        # Remove salutation from name
        name = re.sub(salutation_patterns, "", name, flags=re.IGNORECASE).strip()
        name = name.lstrip(".").strip()

    # Assign salutation only if empty
    if extracted_salutation:
        if not data_section.get("clientSalutation"):
            data_section["clientSalutation"] = extracted_salutation

    # Update cleaned customerName
    data_section["customerName"] = name

    return data_section

def append_year_to_policy_no(data_section):
    import re
    
    if not isinstance(data_section, dict):
        return data_section

    insurer = data_section.get("insuranceCompany", "")
    policy_no = data_section.get("policyNo", "")
    inception = data_section.get("inceptionDate", "")

    if not insurer or not policy_no or not inception:
        return data_section

    insurer_clean = insurer.upper().strip()

    # Allowed insurers
    valid_insurers = [
        "TATA", "TATA AIG", "TATA AIG GENERAL INSURANCE CO LTD",
        "SBI", "SBI GENERAL", "SBI GENERAL INSURANCE COMPANY LIMITED",
        "MANIPAL","MANIPALCIGNA HEALTH INSURANCE COMPANY LIMITED","CARE","CARE HEALTH INSURANCE LIMITED",
    ]

    if insurer_clean not in valid_insurers:
        return data_section

    # Extract year from inception
    match = re.search(r"(\d{4})", inception)
    if not match:
        return data_section

    year = match.group(1)

    # ---------------------------------------------------------
    # NEW: Extract ONLY the leading uninterrupted digit sequence
    # ---------------------------------------------------------
    main_no_match = re.match(r"^(\d+)", policy_no)
    if main_no_match:
        policy_no_clean = main_no_match.group(1)
    else:
        policy_no_clean = policy_no.strip()

    # Avoid duplicates
    if policy_no_clean.endswith(f"-{year}"):
        data_section["policyNo"] = policy_no_clean
        return data_section

    # Final policy number
    final_policy_no = f"{policy_no_clean}-{year}"

    data_section["policyNo"] = final_policy_no
    return data_section





def process_policy_data(data):
    """
    Cleans and enriches policy data:
      1. Removes masked emails/phones.
      2. Normalizes seating capacity (e.g., '2+1' -> 3).
      3. Sets thirdPartyTick = 'YES' if both sumAssured and OD are missing/zero.
    """

    # ---------- Helpers ----------
    def is_empty_or_zero(value):
        if value in ["", " ", "null", "na", "n/a", "None"]:
            return True
        try:
            return float(value) == 0
        except (ValueError, TypeError):
            return False

    def is_masked(value):
        if not isinstance(value, str):
            return False

        v = value.strip()

        # Case 1: Block masking (XXXX, ****)
        if re.search(r'[xX*]{2,}', v):
            return True

        # Case 2: Intermittent masking (i*s*r*n*e)
        if re.search(r'(\w\*){2,}|\*(\w\*)+', v):
            return True

        # Case 3: Masked email local-part
        if "@" in v:
            local = v.split("@", 1)[0]
            if "*" in local or re.search(r'[xX]{2,}', local):
                return True

        return False

    def clean_masked_fields(obj):
        if isinstance(obj, dict):
            for key, val in obj.items():
                key_lower = key.lower()
                if key_lower in ["customeremail"]:
                    if is_masked(val):
                        print(f"[MASKED] Email masked → clearing '{val}'")
                        obj[key] = ""
                elif key_lower in ["customerphone"]:
                    if is_masked(val):
                        print(f"[MASKED] Phone masked → clearing '{val}'")
                        obj[key] = ""
                elif key_lower in ["panno"]:
                    if is_masked(val):
                        print(f"[MASKED] Pan masked → clearing '{val}'")
                        obj[key] = ""
                else:
                    obj[key] = clean_masked_fields(val)
        elif isinstance(obj, list):
            obj = [clean_masked_fields(v) for v in obj]
        return obj

    def normalize_seating_capacity(value):
        if not isinstance(value, str):
            return value
        numbers = re.findall(r'\d+', value)
        if not numbers:
            return value
        total = sum(int(n) for n in numbers)
        #print(f"[SEATING] Raw: '{value}' → Total Seats: {total}")
        return total

    # ---------- Main Processing ----------
    if not isinstance(data, dict):
        return data

    data = clean_masked_fields(data)

    data_section = data.get("response", {}).get("data", {})
    if not isinstance(data_section, dict):
        return data

    # Normalize seating capacity if available
    for seat_key in  ["seatingCapacity"]:
        if seat_key in data_section:
            data_section[seat_key] = normalize_seating_capacity(data_section[seat_key])
    

    # Third-party tick logic
    sum_assured = str(data_section.get("sumAssured", "")).strip()
    own_damage = str(data_section.get("totalOD", "")).strip()

    if is_empty_or_zero(sum_assured) and is_empty_or_zero(own_damage):
        print("[THIRDPARTY] sumAssured and OD missing → setting thirdPartyTick='YES'")
        data_section["thirdPartyTick"] = "YES"
    else:
        data_section["thirdPartyTick"] = ""
    data_section = extract_salutation_and_clean_name(data_section)

    return data
