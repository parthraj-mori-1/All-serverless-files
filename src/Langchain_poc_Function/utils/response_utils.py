from utils.excel_utils import *
from utils.policy_utils import *
from utils.data_cleaning_utils import *
from utils.text_extractor_utils import *
from utils.recovery_utils import *
import json
import re
import copy

def clean_customer_name(name):
    if not name:
        return ""
    # Remove anything appended in brackets like (gstin:- )
    return re.sub(r'\s*\(.*?\)', '', name).strip()


def get_base_json():
    response = s3_client.get_object(
        Bucket='landmark-policy-data',
        Key='json_format1.json'
    )
    return json.loads(response['Body'].read().decode('utf-8'))



def validate_gstin(gstin):
    """
    Validate GSTIN format and return cleaned value or empty string.
    GSTIN format: 15 alphanumeric characters
    - 2 digits (state code)
    - 10 characters (PAN)
    - 1 digit (entity number)
    - 1 character (Z by default)
    - 1 check digit
    """
    if not gstin or gstin in [None, "", " ", "null", "na", "n/a", "NA", "N/A"]:
        return ""
    
    # Convert to string and remove spaces
    gstin_str = str(gstin).strip().replace(" ", "")
    
    # Check if exactly 15 characters
    if len(gstin_str) != 15:
        return ""
    
    # Check if alphanumeric
    if not gstin_str.isalnum():
        return ""
    
    # Check if first 2 characters are digits (state code)
    if not gstin_str[:2].isdigit():
        return ""
    
    # Check if characters 3-12 match PAN format (5 letters, 4 digits, 1 letter)
    pan_part = gstin_str[2:12]
    if not (pan_part[:5].isalpha() and pan_part[5:9].isdigit() and pan_part[9].isalpha()):
        return ""
    
    # Check if 13th character is a digit (entity number)
    if not gstin_str[12].isdigit():
        return ""
    
    # If all validations pass, return the GSTIN
    return gstin_str.upper()

from collections import Counter

def filter_customer_gstin(candidate_gstin, candidate_pan, full_text, max_allowed_occurrence=1):
    """
    Validate GSTIN and PAN independently.
    Return whichever is valid.
    Always returns 2 values.
    """

    if not full_text:
        return "", ""

    text = full_text.upper()

    valid_gstin = ""
    valid_pan = ""

    # Validate GSTIN
    if candidate_gstin:
        gstin = candidate_gstin.strip().upper()
        gstin_count = text.count(gstin)

        if 0 < gstin_count <= max_allowed_occurrence:
            valid_gstin = candidate_gstin

    # Validate PAN
    if candidate_pan:
        pan = candidate_pan.strip().upper()
        pan_count = text.count(pan)

        if 0 < pan_count <= max_allowed_occurrence:
            valid_pan = candidate_pan

    return valid_gstin, valid_pan

def validate_and_fix(engine, chassis, insurer_name, pdf_text, pdf_bytes,product_category, vehicle_number=None, yom=None):
#def validate_and_fix(engine, chassis, insurer_name, pdf_text,product_category, vehicle_number=None, yom=None):
    VIN_REGEX = r'^[A-HJ-NPR-Z0-9]{17}$' 
    ENGINE_REGEX = r'^[A-Z0-9\-\/\.]{6,30}$'
    # Indian vehicle number pattern: XX00XX0000 or XX-00-XX-0000
    VEHICLE_NUMBER_REGEX = r'^[A-Z]{2}[0-9]{2}[A-Z]{1,3}[0-9]{4}$'
    if insurer_name.lower() in ["go digit","shriram","oriental","tata","liberty"]:
        page_index= find_relevant_page_from_text(pdf_text,engine,chassis)
        image_base64 = render_page_image(pdf_bytes, page_index, insurer_name)

        result = call_mistral(image_base64)
         #result = json.loads(raw_output)
        print(result)
        engine=result["EngineNumber"]
        chassis=result["ChassisNumber"]
        vehicle_number=result["VehicleNumber"]

    engine = engine.upper().replace(" ", "") if engine else None
    chassis = chassis.upper().replace(" ", "") if chassis else None
    if vehicle_number:
        vn_clean = vehicle_number.upper().strip()
        if vn_clean in ["NEW", "NEW VEHICLE", "NEWVEHICLE"]:
            vehicle_number = "NEW"
        else:
            vn_clean = vn_clean.split('&')[0].strip()
            vehicle_number = vn_clean.replace('-', '').replace(' ', '')
    else:
        vehicle_number = None

    print(engine,chassis,vehicle_number)
    engine_matches_vin = bool(engine and re.match(VIN_REGEX, engine))
    chassis_matches_vin = bool(chassis and re.match(VIN_REGEX, chassis))

    engine_matches_engine = bool(
        engine and re.match(ENGINE_REGEX, engine) and not engine_matches_vin
    )
    print(engine_matches_engine)
    if insurer_name and insurer_name.lower() == "zurich kotak" and engine and chassis:
        print("Zurich engine check")
        engine = zurich_recover_value(pdf_text, engine, "engine")
        chassis = zurich_recover_value(pdf_text, chassis, "vin")
    # if insurer_name and insurer_name.lower() == "liberty" and engine and chassis:
    #     print("liberty engine check")
    #     engine = liberty_recover_value(pdf_text, engine, "engine")
    #     chassis = liberty_recover_value(pdf_text, chassis, "vin")
    chassis_matches_engine = bool(
        chassis and re.match(ENGINE_REGEX, chassis) and not chassis_matches_vin
    )
    
    # Vehicle number validation
    vehicle_number_matches = bool(vehicle_number and re.match(VEHICLE_NUMBER_REGEX, vehicle_number))
    vehicle_number_matches_engine = bool(
        vehicle_number
        and vehicle_number != "NEW"
        and re.match(ENGINE_REGEX, vehicle_number)
        and not vehicle_number_matches
    )

    print("test:",vehicle_number_matches)
    # Handle YOM 2026 case - vehicle should be marked as 'NEW'
    print(vehicle_number)
        # Check if vehicle_number was swapped with engine
    if vehicle_number_matches_engine and vehicle_number != "NEW":
        if not engine:
            # LLM probably swapped it - move to engine
            engine = vehicle_number
            #print(engine,vehicle_number)
            vehicle_number = None
            vehicle_number_status = "VEHICLE_NUMBER_SWAPPED_TO_ENGINE"
        elif engine and not engine_matches_engine:
            # Engine has invalid value, vehicle_number looks like engine
            # This might be a swap situation
            engine = vehicle_number
            #print(engine,vehicle_number)
            vehicle_number_status = "VEHICLE_NUMBER_MATCHES_ENGINE_PATTERN"
    
    # Validate vehicle number pattern
    if vehicle_number and not vehicle_number_matches and vehicle_number != 'NEW':
        if not vehicle_number_matches_engine:
            vehicle_number_status = "INVALID_VEHICLE_NUMBER_PATTERN"
    
    if yom == 2026 or yom == '2026':
        vehicle_number = 'NEW'
        #print(vehicle_number)
        vehicle_number_status = "NEW_VEHICLE"
    else:
        vehicle_number_status = None
        #print(vehicle_number)
    if (
        insurer_name
        and insurer_name.lower() == "oriental"
        and str(yom) == "2025"
        and (vehicle_number is None or not vehicle_number_matches)
        and product_category in ["PRIVATE - 1 YEAR OD AND 3 YEAR TP","PRIVATE - 3 YEAR OD AND 3 YEAR TP","PRIVATE - 1 YEAR OD AND 5 YEAR TP","PRIVATE - 5 YEAR OD AND 5 YEAR TP"]  # adjust as needed
    ):
        vehicle_number = "NEW"

    # Case 0
    if engine and chassis and engine == chassis:
        if engine_matches_vin:
            return None, engine, vehicle_number, "SAME_VALUE_ASSIGNED_TO_CHASSIS", vehicle_number_status
        if engine_matches_engine:
            return engine, None, vehicle_number, "SAME_VALUE_ASSIGNED_TO_ENGINE", vehicle_number_status
        return engine, chassis, vehicle_number, "SAME_VALUE_UNVERIFIED", vehicle_number_status

    # Case 1: correct
    if engine_matches_engine and chassis_matches_vin:
        return engine, chassis, vehicle_number, "OK", vehicle_number_status

    # Case 2: swapped
    if engine_matches_vin and chassis_matches_engine:
        return chassis, engine, vehicle_number, "SWAPPED", vehicle_number_status

    # Case 3
    if engine_matches_vin and not chassis_matches_vin:
        return None, engine, vehicle_number, "ENGINE_IS_CHASSIS", vehicle_number_status

    # Case 4
    if chassis_matches_engine and not engine_matches_engine:
        return chassis, None, vehicle_number, "CHASSIS_IS_ENGINE", vehicle_number_status

    if engine and chassis:
        return engine, chassis, vehicle_number, "UNVERIFIED_LLM_OUTPUT", vehicle_number_status

    if engine or chassis:
        return engine, chassis, vehicle_number, "PARTIAL_LLM_OUTPUT", vehicle_number_status

    return None, None, vehicle_number, "REJECT", vehicle_number_status



# def validate_and_fix(engine, chassis):
#     VIN_REGEX = r'^[A-HJ-NPR-Z0-9]{17}$'
#     ENGINE_REGEX = r'^[A-Z0-9\-\/\.]{6,20}$'

#     engine = engine.upper() if engine else None
#     chassis = chassis.upper() if chassis else None

#     engine_matches_vin = bool(engine and re.match(VIN_REGEX, engine))
#     chassis_matches_vin = bool(chassis and re.match(VIN_REGEX, chassis))

#     engine_matches_engine = bool(
#         engine and re.match(ENGINE_REGEX, engine) and not engine_matches_vin
#     )
#     chassis_matches_engine = bool(
#         chassis and re.match(ENGINE_REGEX, chassis) and not chassis_matches_vin
#     )

#     # Case 0
#     if engine and chassis and engine == chassis:
#         if engine_matches_vin:
#             return None, engine, "SAME_VALUE_ASSIGNED_TO_CHASSIS"
#         if engine_matches_engine:
#             return engine, None, "SAME_VALUE_ASSIGNED_TO_ENGINE"
#         return engine, chassis, "SAME_VALUE_UNVERIFIED"

#     # Case 1: correct
#     if engine_matches_engine and chassis_matches_vin:
#         return engine, chassis, "OK"

#     # Case 2: swapped
#     if engine_matches_vin and chassis_matches_engine:
#         return chassis, engine, "SWAPPED"

#     # Case 3
#     if engine_matches_vin and not chassis_matches_vin:
#         return None, engine, "ENGINE_IS_CHASSIS"

#     # Case 4
#     if chassis_matches_engine and not engine_matches_engine:
#         return chassis, None, "CHASSIS_IS_ENGINE"

#     if engine and chassis:
#         return engine, chassis, "UNVERIFIED_LLM_OUTPUT"

#     if engine or chassis:
#         return engine, chassis, "PARTIAL_LLM_OUTPUT"

#     return None, None, "REJECT"


def remove_keys_recursive(obj, keys_to_remove):
    if isinstance(obj, dict):
        # Remove matching keys at this level
        for key in keys_to_remove:
            obj.pop(key, None)

        # Recurse deeper
        for k, v in list(obj.items()):
            remove_keys_recursive(v, keys_to_remove)

    elif isinstance(obj, list):
        for item in obj:
            remove_keys_recursive(item, keys_to_remove)

    
def merge_model_into_full(full_json, model_json):
    for key, value in model_json.items():
        if key in full_json:
            if isinstance(full_json[key], dict) and isinstance(value, dict):
                merge_model_into_full(full_json[key], value)
            else:
                full_json[key] = value
        else:
            full_json[key]=value
    return full_json

def process_response_data(result,pdf_raw_text, pdf_text, pdf_byte, insurer_name, tp_context):
#def process_response_data(result,pdf_raw_text, pdf_text, insurer_name, tp_context):
    """
    Process and enrich the extracted response JSON with:
      - Region lookup
      - Vehicle details lookup
      - Policy mapping
      - Insurance company normalization
      - Null cleanup and field count
    """
    data1 = get_base_json()   # 🔥 fresh every invocation
    #print("data (fresh from S3):", data1)
    r1 = merge_model_into_full(copy.deepcopy(data1), result)
    tp= result['response']['data']['basicthirdParty'] 
    r1['response']['data']['thirdParty'] = tp
    # Add region if customer city found
    customer_city = r1['response']['data'].get('customerCity')
    if customer_city:
        region = lookup_region(customer_city, df_city_region)
        if region:
            r1['response']['data']['customerRegion'] = region


    r1['response']['data']['tariff'] = ""
    r1['response']['data']['bGroup'] = "Landmark"

    # Lookup policy based on keyword and company
    od_year = r1['response']['data'].get('OD_Years')
    tp_year = r1['response']['data'].get('TP_Years')
    print("od_year : ",od_year)
    print("tp_year : ",tp_year)
    print(insurer_name)
    make = r1['response']['data'].get('make')
    model = r1['response']['data'].get('model')
    #print(make, model)
    policy_match = lookup_policy_by_keyword_and_company(pdf_text, insurer_name, df_od_policy, od_year, tp_year)
    if policy_match:
        r1['response']['data'].update(policy_match)
        r1['response']['category'] = policy_match.get('category', r1['response'].get('category'))
        if policy_match.get("isStandaloneOD"):
            print("✓ Standalone OD detected → blanking PA Owner & TP")

            r1['response']['data']['paOwner'] = ""
            r1['response']['data']['thirdParty'] = ""
            r1['response']['data']['tpExpiryDate'] = ""
            r1['response']['data']['tpInceptionDate'] = ""   
            r1['response']['data']['tpPolicyNo'] = ""    
    
    else:

        # Add vehicle details if thirdParty is numeric
        print("TP Check")
        vehicle_details = None
        final_tp = None

        third_party_value = r1['response']['data'].get('thirdParty')
        print(third_party_value)

        # 1️⃣ Try LLM TP first (if present)
        if third_party_value:
            try:
                tp_premium = float(third_party_value)

                vehicle_details = lookup_vehicle_details(
                    tp_premium,
                    df_tf_premium,
                    df_tp_premium,
                    od_year,
                    tp_year
                )

                if vehicle_details:
                    final_tp = tp_premium

            except ValueError:
                print("Non-numeric thirdParty value from LLM.")

        # 2️⃣ Fallback ONLY if LLM failed or missing
        if not vehicle_details:
            print("⚠ LLM TP failed or missing. Trying context-based TP fallback...")

            candidate_amounts = extract_amounts_from_context(tp_context)
            print("TP candidates from context:", candidate_amounts)

            for amt in candidate_amounts:
                vehicle_details = lookup_vehicle_details(
                    amt,
                    df_tf_premium,
                    df_tp_premium,
                    od_year,
                    tp_year
                )

                if vehicle_details:
                    final_tp = amt
                    break

        # 3️⃣ Final update (single exit)
        if vehicle_details:
            r1['response']['data']['thirdParty'] = final_tp
            r1['response']['category'] = vehicle_details.get(
                'category', r1['response'].get('category')
            )
            r1['response']['data'].update(vehicle_details)
        else:
            r1['response']['data']['thirdParty'] = ""
            r1['response']['data']['category'] = ""
            r1['response']['data']['productCategory'] = ""
            r1['response']['data']['riskCategory'] = ""

    # Normalize insurance company name using Excel master
    mapped = map_company_name(insurer_name)
    if mapped =="RELIANCE GENERAL INSURANCE CO LTD":
        mapped = "INDUSIND GENERAL INSURANCE COMPANY LIMITED"
    r1['response']['company'] = mapped
    r1['response']['data']['insuranceCompany'] = mapped
    policy_no = r1["response"]["data"].get("policyNo", "")

    if insurer_name == "GO DIGIT" and isinstance(policy_no, str) and "/" in policy_no:
        policy_no = policy_no.split("/")[0].strip()
        r1["response"]["data"]["policyNo"] = policy_no

    if insurer_name == "HDFC" and isinstance(policy_no, str):
        policy_no = policy_no.replace(" ","").strip()
        r1["response"]["data"]["policyNo"] = policy_no
    
    policy_category = r1["response"]["data"].get("productCategory", "").upper()
    ALLOWED_TP_CATEGORIES = {
        "PRIVATE-1 YEAR OD",
        "PRIVATE - 1 YEAR OD AND 3 YEAR TP",
        "PRIVATE - 1 YEAR OD AND 5 YEAR TP",
    }
    if policy_category not in ALLOWED_TP_CATEGORIES:
        # Customer rule: TP details must be blank
        r1["response"]["data"]["tpExpiryDate"] = ""
        r1["response"]["data"]["tpInceptionDate"] = ""
        r1["response"]["data"]["tpPolicyNo"] = ""
        r1["response"]["data"]["tpInsuranceCompany"] = ""
    else:
        # Allowed category → keep extracted values (do nothing)
        pass


    mapped1 = map_make_name(make, model)
    r1['response']['data']['make'] = mapped1
    extracted_model = r1['response']['data'].get('model')
    extracted_variant= r1['response']['data'].get('variant')
    model_clean, variant_clean = split_model_and_variant(extracted_model, mapped1, df_make, extracted_variant)

    r1['response']['data']['model'] = model_clean
    r1['response']['data']['variant'] = variant_clean
    

    r1['response']['data'] = append_year_to_policy_no(r1['response']['data'])

    gstin = r1['response']['data'].get('customerGstin', '')
    pan = r1['response']['data'].get('customerpanNo', '')
    gstin = validate_gstin(gstin)
    gstin,pan = filter_customer_gstin(gstin, pan, pdf_text)
    r1['response']['data']['gstin'] = gstin
    r1['response']['data']['panNo'] = pan
    engine = r1['response']['data'].get('engineNo')
    chassis = r1['response']['data'].get('chassisNo')
    vehicle = r1['response']['data'].get('vehicleNo')
    yom = r1['response']['data'].get('yom')
    #engine, chassis, vehicle, status1, status2 = validate_and_fix(engine, chassis, insurer_name, pdf_raw_text, policy_category, vehicle, yom)
    engine, chassis, vehicle, status1, status2 = validate_and_fix(engine, chassis, insurer_name, pdf_raw_text, pdf_byte, policy_category, vehicle, yom)
    r1['response']['data']['engineNo'] = engine
    r1['response']['data']['chassisNo'] = chassis
    r1['response']['data']['vehicleNo'] = vehicle
    # Remove null-like keys
    fuelType = r1['response']['data'].get('fuelType')

    if isinstance(fuelType, str):
        clean_fuel = re.sub(r"[\(\[\{<].*?[\)\]\}>]", "", fuelType).strip()
    else:
        clean_fuel = fuelType  # keep as is or convert to empty string

    r1['response']['data']['fuelType'] = clean_fuel
    corrected_sumassured = resolve_sum_assured(r1['response']['data']['sumAssured'],pdf_text)
    r1['response']['data']['sumAssured'] = corrected_sumassured
    r1['response']['data']["vehicleCCOrGVW"] = validate_vehicle_cc_or_gvw(r1['response']['data']["vehicleCCOrGVW"])
    engine_no = r1['response']['data'].get('engineNo')
    if isinstance(engine_no, str):
        r1['response']['data']['engineNo'] = engine_no.replace(" ", "")
    r1['response']['data']['yom'] = extract_yom(r1['response']['data'].get('yom'))

    posp = r1['response']['data'].get('productPOSP')
    if isinstance(posp, str) and posp.strip().lower() == "landmark insurance brokers private ltd":
        r1['response']['data']['productPOSP'] = ""
    r1['response']['data']['productPOSP'] = "Yes" if r1['response']['data'].get('POSPName') and r1['response']['data'].get('POSPPAN') else ""
    if r1["response"]["data"]["businessLockedAt"]:
        city = r1["response"]["data"]["businessLockedAt"].strip()
        # If city contains "delhi" (case-insensitive), set it to just "Delhi"
        if "delhi" in city.lower():
            r1["response"]["data"]["businessLockedAt"] = "DELHI"
    veh_no = r1['response']['data'].get('vehicleNo', '')
    if isinstance(veh_no, str) and veh_no.strip().upper().startswith("NEW"):
        r1['response']['data']['vehicleNo'] = "APPLIEDFOR"
    extracted_bank = r1['response']['data'].get('bankName', '')
    hypothecation_source = r1['response']['data'].get('hypothecation', '')

    if isinstance(extracted_bank, str) and isinstance(hypothecation_source, str):
        if extracted_bank.strip().lower() == hypothecation_source.strip().lower():
            r1['response']['data']['bankName'] = ""
    r1_clean = process_policy_data(r1)
    # Example input from JSON
    raw_name = r1['response']['data'].get('customerName', '')

    # Clean and reassign
    r1['response']['data']['customerName'] = clean_customer_name(raw_name)
    r1_clean = clean_all_fields(r1_clean)
    r1_clean = sanitize_all_fields(r1_clean)
    data_fields = r1_clean.get('response', {}).get('data', {})
    filled_fields = sum(
        1 for v in data_fields.values()
        if v not in [None, "", " ", "null", "na", "n/a", "NA", "N/A"]
    )
    r1_clean['response']['count'] = filled_fields
    key = ["OD_Years", "TP_Years","basicthirdParty","customerpanNo","customerGstin","isStandaloneOD"]
    remove_keys_recursive(r1_clean, key)

    print(f"Filled data fields")


    return r1_clean