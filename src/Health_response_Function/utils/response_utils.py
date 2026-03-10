import json
import re
import copy
from utils.excel_utils import *
from utils.data_cleaning_utils import *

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

def get_base_json():
    response = s3_client.get_object(
        Bucket='landmark-policy-data',
        Key='health.json'
    )
    return json.loads(response['Body'].read().decode('utf-8'))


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

def map_keys(target_json, source_json, key_mapping):
    """
    Maps values from source_json to target_json using key_mapping.
    
    Args:
        target_json: The JSON to be updated (r1)
        source_json: The JSON to get values from (result)
        key_mapping: Dict with format {source_key: target_key}
    """
    for source_key, target_key in key_mapping.items():
        if source_key in source_json:
            target_json[target_key] = source_json[source_key]
    
    return target_json


def map_business_lock_at(r1, insurer_name):
    """
    Maps PolicyIssuingCity or PolicyServicingCity to BusinessLockAt based on company name.
    
    Args:
        r1: The JSON dict with data
        insurer_name: Company name from the LLM result
    """
    keyword_map = {
        "manipal": "PolicyServicingCity",
        "iffco": "PolicyServicingCity",
        "aditya": "PolicyIssuingCity",
        "bajaj": "PolicyIssuingCity",
        "care": "PolicyIssuingCity",
        "hdfc": "PolicyIssuingCity",
        "icici": "PolicyServicingCity",
        "liberty": "PolicyServicingCity",
        "niva": "PolicyServicingCity",
        "reliance": "PolicyIssuingCity",
        "star": "PolicyIssuingCity",
        "royal": "PolicyIssuingCity"
    }
    
    insurer_lower = insurer_name.lower()
    
    # Get the source key based on company
    source_key = keyword_map.get(insurer_lower)
    
    if source_key and source_key in r1['data']:
        r1['data']['BusinessLockAt'] = r1['data'][source_key]
    
    return r1

def process_response_data(result, pdf_text, insurer_name):

    data1 = get_base_json()  
    #print("data (fresh from S3):", data1)
    r1 = merge_model_into_full(copy.deepcopy(data1), result)
    key_mapping = {
        'ClientAddress1': 'Address1',  # result has 'client_address', r1 needs 'address'
        'ClientAddress2': 'Address2',
        'ClientAddress3':'Address3',
        'ClientCity':'City',
        'Clientpincode':'pincode',
        'ClientEmail':'Email',
        'ClientMobile':'Mobile',
        'PolicyExpiryDate':'ExpiryDate',
        'PolicyInceptionDate':'InceptionDate'
    }
    
    r1['data'] = map_keys(r1['data'], result['data'], key_mapping)
    r1 = map_business_lock_at(r1, insurer_name)
    plan_name=r1['data'].get('PlanName')
    product_name=r1['data'].get('ProductName')
    insured_count = len(r1.get('data', {}).get('InsuredDetails', []))
    print(insured_count)
    # Check if IDV already exists
    idv_value = r1['data'].get("IDV")

    if idv_value in [None, "", 0, "0"]:
        
        # Extract sum assured values
        sum_values = [
            int(member.get("InsuredSumInsured", 0))
            for member in r1['data'].get("InsuredDetails", [])
            if member.get("InsuredSumInsured")
        ]

        if sum_values:
            unique_values = list(set(sum_values))

            # If all same → use that single value
            if len(unique_values) == 1:
                r1['data']['IDV']= unique_values[0]
            else:
                # If different (rare case) → take max
               r1['data']['IDV'] = max(unique_values)

    # Add region if customer city found
    customer_city = r1['data'].get('City')
    if customer_city:
        region = lookup_region(customer_city, df_city_region)
        if region:
            r1['data']['Region'] = region

    policy_details = lookup_category_details(insurer_name, pdf_text, insured_count, plan_name, product_name)
    if policy_details:
        print(policy_details)
        r1['data'].update(policy_details)
        r1['category'] = policy_details.get('Category', r1.get('category'))
    else:
        print("No matching policy found")
    insurer_lower = insurer_name.lower()        
    # Normalize insurance company name using Excel master
    SELF_RELATION_MAP = {
    "care": "MEMBER",
    "niva": "APPLICANT",
    "manipal": "PRIMARY MEMBER"
    }

    for insured in r1.get("InsuredDetails", []):
        if insured.get("InsuredRelation", "").lower().strip() == "self":
            insured["InsuredRelation"] = SELF_RELATION_MAP.get(insurer_lower,"SELF")
    chq = r1['data'].get("ChqMode", "")
    if chq:
        chq = str(chq).upper()
    if insurer_lower =="care" and chq == "IPG":
        r1['data']['ChqMode']="ONLINE"
    if insurer_lower =="manipal" and chq == "DIRECTDEBIT":
        r1['data']['ChqMode']="ONLINE"
    mapped = map_company_name(insurer_name)
    r1['company'] = mapped
    r1['data']['InsCompany'] = mapped
    policy_no = r1["data"].get("PolicyNo", "")
    r1['data'] = append_year_to_policy_no(r1['data'])

    # posp = r1['data'].get('PospProduct')
    # if isinstance(posp, str) and posp.strip().lower() == "landmark insurance brokers private ltd":
    #     r1['data']['PospProduct'] = ""
    # r1['data']['PospProduct'] = "Yes" if r1['data'].get('POSPName') and r1['data'].get('POSPPAN') else ""
    if r1["data"]["BusinessLockAt"]:
        city = r1["data"]["BusinessLockAt"].strip()
        # If city contains "delhi" (case-insensitive), set it to just "Delhi"
        if "delhi" in city.lower():
            r1["data"]["BusinessLockAt"] = "DELHI"          
    r1_clean = process_policy_data(r1)
    r1_clean = extract_salutation_and_clean_name(r1_clean)
    r1_clean = clean_all_fields(r1_clean)
    data_fields = r1_clean.get('data', {})
    filled_fields = sum(
        1 for v in data_fields.values()
        if v not in [None, "", " ", "null", "na", "n/a", "NA", "N/A"]
    )
    r1_clean['count'] = filled_fields
    key = ["PolicyIssuingCity","PolicyServicingCity","PolicyPlaceofSupply","InsuredSumInsured", "InsuredSumAssuredtype","PlanName","ProductName","ClientAddress1","ClientAddress2","ClientAddress3","ClientCity","Clientpincode","ClientEmail","ClientMobile","PolicyExpiryDate","PolicyInceptionDate"]
    remove_keys_recursive(r1_clean, key)
    print(f"Filled data fields")


    return r1_clean