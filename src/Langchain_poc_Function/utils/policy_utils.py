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

    # Assign salutation only if empty
    if extracted_salutation:
        if not data_section.get("clientSalutation"):
            data_section["clientSalutation"] = extracted_salutation

    # Update cleaned customerName
    data_section["customerName"] = name

    return data_section

def append_year_to_policy_no(data_section):
    """
    Rules:
    1. If insurer is TATA or SBI → append policy start year.
    2. Before appending:
         • If TATA policy has suffix patterns like '01 00', remove them.
    3. No duplicate year appending.
    """

    if not isinstance(data_section, dict):
        return data_section

    insurer = data_section.get("insuranceCompany", "")
    policy_no = data_section.get("policyNo", "")
    inception = data_section.get("inceptionDate", "")

    if not insurer or not policy_no or not inception:
        return data_section

    insurer_clean = insurer.upper().strip()

    # Valid insurers for year appending
    valid_insurers = [
        "TATA", "TATA AIG", "TATA AIG GENERAL INSURANCE CO LTD",
        "SBI", "SBI GENERAL", "SBI GENERAL INSURANCE COMPANY LIMITED"
    ]

    if insurer_clean not in valid_insurers:
        return data_section

    import re
    match = re.search(r"(\d{4})", inception)
    if not match:
        return data_section

    year = match.group(1)

    # Avoid double-appending
    if policy_no.endswith(f"-{year}") or policy_no.endswith(f"/{year}"):
        return data_section

    if "TATA" in insurer_clean:
        # common suffix patterns: "01 00" or "01 0" or "01    00"
        tata_suffix_pattern = r"\s0{0,}1\s0{1,}$"

        cleaned_policy_no = re.sub(tata_suffix_pattern, "", policy_no).strip()

        # enforce cleaned version only if changed
        if cleaned_policy_no != policy_no:
            policy_no = cleaned_policy_no

    updated_policy_no = f"{policy_no}-{year}"
    data_section["policyNo"] = updated_policy_no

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
        return bool(re.search(r'[xX*]{2,}', value)) or "XXXX" in value.upper()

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
        print(f"[SEATING] Raw: '{value}' → Total Seats: {total}")
        return total

    # ---------- Main Processing ----------
    if not isinstance(data, dict):
        return data

    data = clean_masked_fields(data)

    data_section = data.get("response", {}).get("data", {})
    if not isinstance(data_section, dict):
        return data

    # Normalize seating capacity if available
    for seat_key in  ["passanger", "seatingCapacity"]:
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
