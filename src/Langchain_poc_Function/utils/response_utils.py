from utils.excel_utils import *
from utils.policy_utils import *
from utils.data_cleaning_utils import *
import json


response1 = s3_client.get_object(Bucket='landmark-policy-data', Key='json_format1.json')
json_data1 = response1['Body'].read().decode('utf-8')
data1 = json.loads(json_data1)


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

def process_response_data(result, pdf_text):
    """
    Process and enrich the extracted response JSON with:
      - Region lookup
      - Vehicle details lookup
      - Policy mapping
      - Insurance company normalization
      - Null cleanup and field count
    """

    r1 = merge_model_into_full(data1.copy(), result)


    # Add region if customer city found
    customer_city = r1['response']['data'].get('customerCity')
    if customer_city:
        region = lookup_region(customer_city, df_city_region)
        if region:
            r1['response']['data']['customerRegion'] = region


    r1['response']['data']['tariff'] = ""
    r1['response']['data']['bGroup'] = "Landmark"

    # Lookup policy based on keyword and company
    insurer_name = r1['response']['data'].get('insuranceCompany')
    od_year = r1['response']['data'].get('OD_Years')
    tp_year = r1['response']['data'].get('TP_Years')
    print("od_year : ",od_year)
    print("tp_year : ",tp_year)
    print(insurer_name)
    make = r1['response']['data'].get('make')
    model = r1['response']['data'].get('model')
    print(make, model)
    policy_match = lookup_policy_by_keyword_and_company(pdf_text, insurer_name, df_od_policy, od_year, tp_year)
    print("policy_match : ",policy_match)
    if policy_match:
        r1['response']['data'].update(policy_match)
        r1['response']['category'] = policy_match.get('category', r1['response'].get('category'))

    # Add vehicle details if thirdParty is numeric
    third_party_value = r1['response']['data'].get('thirdParty')
    if third_party_value:
        try:
            tp_premium = float(third_party_value)
            vehicle_details = lookup_vehicle_details(tp_premium, df_tf_premium, df_tp_premium, od_year, tp_year)
            if vehicle_details:
                r1['response']['category'] = vehicle_details.get('category', r1['response'].get('category'))
                r1['response']['data'].update(vehicle_details)
        except ValueError:
            print("Non-numeric thirdParty value, skipping vehicle lookup.")

    # Normalize insurance company name using Excel master
    mapped = map_company_name(insurer_name)
    r1['response']['company'] = mapped
    r1['response']['data']['insuranceCompany'] = mapped
    
    mapped1 = map_make_name(make, model)
    r1['response']['data']['make'] = mapped1
    extracted_model = r1['response']['data'].get('model')
    extracted_variant= r1['response']['data'].get('variant')
    model_clean, variant_clean = split_model_and_variant(extracted_model, mapped1, df_make, extracted_variant)

    r1['response']['data']['model'] = model_clean
    r1['response']['data']['variant'] = variant_clean

    r1['response']['data'] = append_year_to_policy_no(r1['response']['data'])
    veh_no = r1['response']['data'].get('vehicleNo', '')
    if isinstance(veh_no, str) and veh_no.strip().upper() == "NEW":
        r1['response']['data']['vehicleNo'] = "APPLIEDFOR"
    # Remove null-like keys
    fuelType = r1['response']['data'].get('fuelType')

    if isinstance(fuelType, str):
        clean_fuel = re.sub(r"[\(\[\{<].*?[\)\]\}>]", "", fuelType).strip()
    else:
        clean_fuel = fuelType  # keep as is or convert to empty string

    r1['response']['data']['fuelType'] = clean_fuel
    r1_clean = process_policy_data(r1)
    r1_clean = clean_all_fields(r1_clean)
    data_fields = r1_clean.get('response', {}).get('data', {})
    filled_fields = sum(
        1 for v in data_fields.values()
        if v not in [None, "", " ", "null", "na", "n/a", "NA", "N/A"]
    )
    r1_clean['response']['count'] = filled_fields
    key = ["OD_Years", "TP_Years"]
    remove_keys_recursive(r1_clean, key)

    print(f"Filled data fields: {r1_clean}")


    return r1_clean