from utils.excel_utils import *
import math
import numpy as np
import json
from datetime import datetime

response1 = s3_client.get_object(Bucket='landmark-policy-data', Key='json_format1.json')
json_data1 = response1['Body'].read().decode('utf-8')
data1 = json.loads(json_data1)
DATE_FIELDS = {
    "expiryDate",
    "inceptionDate",
    "issuanceDate",
    "tpExpiryDate",
    "tpInceptionDate",
    "chequeDate"
}


def remove_nulls(d):
    """Recursively replace None, NaN, or blank/NA-like values with empty strings while keeping keys."""
    def is_null_like(x):
        """Helper: detect null-like or blank values."""
        if x is None:
            return True
        if isinstance(x, float) and math.isnan(x):
            return True
        if isinstance(x, np.generic) and np.isnan(x):
            return True
        if isinstance(x, str) and x.strip().lower() in ["", "na", "n/a", "null"]:
            return True
        return False

    if isinstance(d, dict):
        return {
            k: remove_nulls(v) if not is_null_like(v) else ""
            for k, v in d.items()
        }
    elif isinstance(d, list):
        return [
            remove_nulls(i) if not is_null_like(i) else ""
            for i in d
        ]
    else:
        return "" if is_null_like(d) else d
    
def format_date_fields(d):
    """Recursively normalize only known date fields into dd-MMM-yyyy format."""
    def try_format_date(value):
        if not isinstance(value, str):
            return value
        value = value.strip()
        if not value:
            return value
        possible_formats = [
            "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d-%b-%Y",
            "%d.%m.%Y", "%m/%d/%Y", "%d %b %Y", "%d %B %Y"
        ]
        for fmt in possible_formats:
            try:
                dt = datetime.strptime(value, fmt)
                return dt.strftime("%d-%b-%Y")
            except ValueError:
                continue
        return value

    if isinstance(d, dict):
        new_dict = {}
        for k, v in d.items():
            if k in DATE_FIELDS and isinstance(v, str):
                new_dict[k] = try_format_date(v)
            else:
                new_dict[k] = format_date_fields(v)
        return new_dict
    elif isinstance(d, list):
        return [format_date_fields(i) for i in d]
    else:
        return d

    
def merge_model_into_full(full_json, model_json):
    for key, value in model_json.items():
        if key in full_json:
            if isinstance(full_json[key], dict) and isinstance(value, dict):
                merge_model_into_full(full_json[key], value)
            else:
                full_json[key] = value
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

    # Add vehicle details if thirdParty is numeric
    third_party_value = r1['response']['data'].get('thirdParty')
    if third_party_value:
        try:
            tp_premium = float(third_party_value)
            vehicle_details = lookup_vehicle_details(tp_premium, df_tf_premium, df_tp_premium)
            if vehicle_details:
                r1['response']['category'] = vehicle_details.get('category', r1['response'].get('category'))
                r1['response']['data'].update(vehicle_details)
        except ValueError:
            print("Non-numeric thirdParty value, skipping vehicle lookup.")

    r1['response']['data']['tariff'] = ""
    r1['response']['data']['bGroup'] = "Landmark"
    r1['response']['data']['customerEmail']=""
    r1['response']['data']['customerPhone']=""

    # Lookup policy based on keyword and company
    insurer_name = r1['response']['data'].get('insuranceCompany')
    print(insurer_name)
    policy_match = lookup_policy_by_keyword_and_company(pdf_text, insurer_name, df_od_policy)
    if policy_match:
        r1['response']['data'].update(policy_match)
        r1['response']['category'] = policy_match.get('category', r1['response'].get('category'))

    # Normalize insurance company name using Excel master
    mapped = map_company_name(insurer_name)
    r1['response']['company'] = mapped
    r1['response']['data']['insuranceCompany'] = mapped
    # Remove null-like keys
    r1_clean = remove_nulls(r1)
    r1_clean = format_date_fields(r1_clean)
    data_fields = r1_clean.get('response', {}).get('data', {})
    filled_fields = sum(
        1 for v in data_fields.values()
        if v not in [None, "", " ", "null", "na", "n/a", "NA", "N/A"]
    )
    r1_clean['response']['count'] = filled_fields
    print(f"Filled data fields: {r1_clean}")


    return r1_clean