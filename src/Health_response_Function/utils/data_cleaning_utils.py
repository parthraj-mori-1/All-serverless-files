import math
import numpy as np
from datetime import datetime
import re



def extract_salutation_and_clean_name(data_section):
    """
    Extracts salutation from clientName and moves it to clientSalutation.
    Also removes '*' and cleans spacing.
    """

    if not isinstance(data_section, dict):
        print("not found")
        return data_section

    raw_name = data_section['data'].get("ClientName", "")
    if not isinstance(raw_name, str) or raw_name.strip() == "":
        print("not found")
        return data_section

    # Pattern matches salutations with or without dot
    salutation_patterns = r"^(mr|mrs|miss|ms|m/s|shri|smt)\.?\s+"
    
    name = raw_name.replace("*", "").strip()
    print(raw_name)

    # Try to extract salutation
    sal_match = re.match(salutation_patterns, name, re.IGNORECASE)
    print(sal_match)
    if sal_match:
        # Keep salutation as it appears in original text (with original case/dots)
        extracted_salutation = sal_match.group(0).strip()  # group(0) = full match
        print(extracted_salutation)
        if not data_section['data'].get("PersonalTitle"):
            data_section['data']["PersonalTitle"] = extracted_salutation

        # Remove salutation from name
        name = re.sub(salutation_patterns, "", name, flags=re.IGNORECASE).strip()
        print(name)
    # Update cleaned name
    data_section['data']["ClientName"] = name

    return data_section

def append_year_to_policy_no(data_section):
    import re
    
    if not isinstance(data_section, dict):
        return data_section

    insurer = data_section.get("InsCompany", "")
    policy_no = data_section.get("PolicyNo", "")
    inception = data_section.get("InceptionDate", "")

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
        data_section["PolicyNo"] = policy_no_clean
        return data_section

    # Final policy number
    final_policy_no = f"{policy_no_clean}-{year}"

    data_section["PolicyNo"] = final_policy_no
    return data_section


def process_policy_data(data):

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
                if key_lower in ["email"]:
                    if is_masked(val):
                        print(f"[MASKED] Email masked → clearing '{val}'")
                        obj[key] = ""
                elif key_lower in ["mobile"]:
                    if is_masked(val):
                        print(f"[MASKED] Phone masked → clearing '{val}'")
                        obj[key] = ""
                elif key_lower in ["posppanno"]:
                    if is_masked(val):
                        print(f"[MASKED] Pan masked → clearing '{val}'")
                        obj[key] = ""
                else:
                    obj[key] = clean_masked_fields(val)
        elif isinstance(obj, list):
            obj = [clean_masked_fields(v) for v in obj]
        return obj

    # ---------- Main Processing ----------
    if not isinstance(data, dict):
        return data

    data = clean_masked_fields(data)
    return data


DATE_FIELDS = {
    "ExpiryDate",
    "InceptionDate",
    "PolicyissueDate",
    "InsuredDOB",
    "NomineeDOB",
    "ChqDate"
}


# -------------------------------------------------
# Null Cleaner
# -------------------------------------------------
def remove_nulls(data):
    """Recursively replace None, NaN, or blank/NA-like values with empty strings while keeping keys."""

    def is_null_like(x):
        if x is None:
            return True
        if isinstance(x, float) and math.isnan(x):
            return True
        if isinstance(x, np.generic) and np.isnan(x):
            return True
        if isinstance(x, str) and x.strip().lower() in ["", "na", "n/a", "null","none","not mentioned","not specified","not available","not applicable"]:
            return True
        return False

    if isinstance(data, dict):
        return {k: remove_nulls(v) if not is_null_like(v) else "" for k, v in data.items()}
    elif isinstance(data, list):
        return [remove_nulls(i) if not is_null_like(i) else "" for i in data]
    else:
        return "" if is_null_like(data) else data


# -------------------------------------------------
# Numeric Normalizer
# -------------------------------------------------
def normalize_numeric_fields(data, parent_key="root"):
    """
    Recursively convert numeric-like values (floats or numeric strings)
    to integers ONLY for specified financial fields.
    """

    # List of allowed keys for numeric conversion
    allowed_keys = {
        "chqamount",
        "idv",
        "premium",
        "servicetaxamt",
        "servicetaxper"
    }

    def convert_num(value, key_path, key_name):
        # Convert only for allowed keys
        if not any(allowed in key_name.lower() for allowed in allowed_keys):
            return value

        # Float → Integer
        if isinstance(value, float):
            int_val = int(value)
            #print(f"[NUMERIC] {key_path}: Float {value} → Int {int_val}")
            return int_val

        # String numeric → Integer
        if isinstance(value, str):
            try:
                cleaned = value.replace(",", "").strip()
                num = float(cleaned)
                return int(num)
            except ValueError:
                return value

        # NumPy numeric → Integer
        if isinstance(value, np.generic):
            int_val = int(value)
            #print(f"[NUMERIC] {key_path}: NumPy {value} → Int {int_val}")
            return int_val

        return value

    # Recursive handling
    if isinstance(data, dict):
        result = {}
        for k, v in data.items():
            key_path = f"{parent_key}.{k}"
            if isinstance(v, (dict, list)):
                result[k] = normalize_numeric_fields(v, key_path)
            else:
                result[k] = convert_num(v, key_path, k)
        return result

    elif isinstance(data, list):
        return [normalize_numeric_fields(i, f"{parent_key}[{idx}]") for idx, i in enumerate(data)]

    else:
        return data


# -------------------------------------------------
#  Date Formatter
# -------------------------------------------------
def format_date_fields(data):
    """Recursively normalize known date fields into dd-MMM-yyyy format."""
    def try_format_date(value):
        if not isinstance(value, str):
            return value
        value = value.strip()
        if not value:
            return value

        # common formats (include time variants)
        possible_formats = [
            "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d-%b-%Y",
            "%d.%m.%Y", "%m/%d/%Y", "%d %b %Y", "%d %B %Y",
            # time-containing variants
            "%d %b %Y %H:%M", "%d %b %Y %H:%M:%S",
            "%d-%b-%Y %H:%M", "%d-%b-%Y %H:%M:%S",
            "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"
        ]

        # Try strict formats first
        for fmt in possible_formats:
            try:
                dt = datetime.strptime(value, fmt)
                return dt.strftime("%d-%b-%Y")
            except ValueError:
                continue

        # Fallback 1: if there's an obvious time portion (HH:MM or HH:MM:SS), strip it and try again
        # Keep up to the first 3 tokens (e.g. '21 Nov 2025 02:17' -> '21 Nov 2025')
        tokens = value.split()
        if len(tokens) >= 3:
            candidate = " ".join(tokens[:3])
            for fmt in ["%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d"]:
                try:
                    dt = datetime.strptime(candidate, fmt)
                    return dt.strftime("%d-%b-%Y")
                except ValueError:
                    continue

        # Fallback 2: try to extract a dd, mon, yyyy pattern with regex
        m = re.search(r"(\d{1,2}[-/ ]\w{3,9}[-/ ]\d{4})", value)
        if m:
            candidate = m.group(1)
            for fmt in ["%d-%b-%Y", "%d %b %Y", "%d-%m-%Y", "%d/%m/%Y"]:
                try:
                    dt = datetime.strptime(candidate, fmt)
                    return dt.strftime("%d-%b-%Y")
                except ValueError:
                    continue

        # Fallback 3: if python-dateutil is installed, use it for very flexible parsing
        try:
            from dateutil import parser as _parser
            dt = _parser.parse(value, fuzzy=True)
            return dt.strftime("%d-%b-%Y")
        except Exception:
            # dateutil not available or parsing failed -> return original value
            return value

    if isinstance(data, dict):
        result = {}
        for k, v in data.items():
            if k in DATE_FIELDS and isinstance(v, str):
                result[k] = try_format_date(v)
            else:
                result[k] = format_date_fields(v)
        return result
    elif isinstance(data, list):
        return [format_date_fields(i) for i in data]
    else:
        return data



# -------------------------------------------------
#   Unified Cleanup Function
# -------------------------------------------------
def clean_all_fields(data):
    """
    Master function that:
      1. Removes null-like values
      2. Formats known date fields
      3. Normalizes numeric fields
    """
    print("[CLEANUP] Starting data cleaning process...")

    cleaned_nulls = remove_nulls(data)
    print("[CLEANUP] Null cleanup complete → Empty values replaced")

    formatted_dates = format_date_fields(cleaned_nulls)
    print("[CLEANUP] Date formatting complete → All known date fields standardized")

    normalized_numbers = normalize_numeric_fields(formatted_dates)
    print("[CLEANUP] Numeric normalization complete → All numbers converted to integers")

    print("[CLEANUP] Data cleaning finished successfully.")
    return normalized_numbers
