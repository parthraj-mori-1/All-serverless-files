import base64
import boto3
from io import BytesIO
import pandas as pd
import fitz
import concurrent.futures
from botocore.exceptions import ClientError
from langchain_aws.chat_models import ChatBedrock
import math
import json
import numpy as np

# Initialize AWS clients
s3_client = boto3.client("s3")
bedrock = boto3.client(service_name='bedrock', region_name='ap-south-1')

bedrock_runtime = boto3.client(service_name='bedrock-runtime', region_name='ap-south-1')

llm = ChatBedrock(
    client=bedrock_runtime,
    model_id="anthropic.claude-3-haiku-20240307-v1:0",
    temperature=0,
    model_kwargs={"max_tokens": 8000}
)

# Load Excel files from S3
excel_response_tf = s3_client.get_object(Bucket='policy-typejson', Key='TP Amount.xlsx')
excel_file_tf = BytesIO(excel_response_tf['Body'].read())
df_tf_premium = pd.read_excel(excel_file_tf, sheet_name='Sheet1')
df_tp_premium = pd.read_excel(excel_file_tf, sheet_name='Electric')

excel_response_city = s3_client.get_object(Bucket='policy-typejson', Key='City Region Mapping.xlsx')
excel_file_city = BytesIO(excel_response_city['Body'].read())
df_city_region = pd.read_excel(excel_file_city)

response = s3_client.get_object(Bucket='policy-typejson', Key='json_format1.json')
json_data = response['Body'].read().decode('utf-8')
data = json.loads(json_data)
data_json_str = json.dumps(data)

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



def lookup_region(city, df):
    if not city or 'City' not in df.columns or 'RegionName' not in df.columns:
        return None
    city_clean = city.strip().lower()
    df['City_clean'] = df['City'].str.strip().str.lower()
    match = df[df['City_clean'] == city_clean]
    return match['RegionName'].iloc[0] if not match.empty else None

def lookup_vehicle_details(tp_premium, df_tf_premium, df_tp_premium):
    if tp_premium is None:
        return None
    tf_match = df_tf_premium[df_tf_premium['TariffPremium'] == tp_premium]
    if not tf_match.empty:
        return {
            'productName': tf_match['Product'].iloc[0],
            'category': tf_match['Category'].iloc[0],
            'productCategory': tf_match['Category'].iloc[0],
            'riskCategory': tf_match['Risk Category'].iloc[0]
        }
    tp_match = df_tp_premium[df_tp_premium['TP Premium'] == tp_premium]
    if not tp_match.empty:
        return {
            'productName': tp_match['Product'].iloc[0],
            'category': tp_match['Category'].iloc[0],
            'productCategory': tp_match['Category'].iloc[0],
            'riskCategory': tp_match['Risk Category'].iloc[0]
        }
    return None

def lambda_handler(event, context):
    # Authentication
    if 'headers' not in event or 'Authorization' not in event['headers']:
        return {
            'statusCode': 401,
            'body': 'Unauthorized Missing Credentials'
        }

    auth_header = event['headers']['Authorization']
    if not auth_header.startswith("Basic "):
        return {
            'statusCode': 401,
            'body': 'Invalid Authorization header'
        }

    encoded_str = auth_header[len("Basic "):]
    decoded_bytes = base64.b64decode(encoded_str)
    decoded_str = decoded_bytes.decode('utf-8')
    username, password = decoded_str.split(':', 1)

    client = boto3.client('cognito-idp')
    try:
        auth_response = client.initiate_auth(
            ClientId='qajhg3bnco61h5j7031k2dpr4',
            AuthFlow='USER_PASSWORD_AUTH',
            AuthParameters={
                'USERNAME': username,
                'PASSWORD': password
            }
        )

        if 'ChallengeName' in auth_response and auth_response['ChallengeName'] == 'NEW_PASSWORD_REQUIRED':
            client.admin_set_user_password(
                UserPoolId='ap-south-1_9vSappQHc',
                Username=username,
                Password=password,
                Permanent=True
            )

            auth_response = client.initiate_auth(
                ClientId='qajhg3bnco61h5j7031k2dpr4',
                AuthFlow='USER_PASSWORD_AUTH',
                AuthParameters={
                    'USERNAME': username,
                    'PASSWORD': password
                }
            )

        access_token = auth_response['AuthenticationResult']['AccessToken']
        client.get_user(AccessToken=access_token)

    except ClientError as e:
        return {
            'statusCode': 401,
            'body': json.dumps({'error': 'Unauthorized: ' + str(e)})
        }

    if 'body' not in event:
        return {
            'statusCode': 400,
            'body': json.dumps({'error': 'Missing PDF content'})
        }

    file_content = base64.b64decode(event['body'])
    pdf_document = fitz.open(stream=file_content, filetype="pdf")
    pdf_text = "".join(page.get_text() for page in pdf_document)
    #print(pdf_text)

    # Build prompt and invoke via LangChain ChatBedrock
    prompt_text = (
        "You are a vehicle insurance policy specialist and entity extraction expert. "
        "Given the content of a policy document, extract the following entities using the JSON schema strictly. "
        "Follow all instructions exactly.\n\n"
        "Instructions:\n"
        "• Do not normalize values.\n"
        "• Remove commas from numeric values.\n"
        "• Round off decimal values to nearest integers as per context.\n"
        "• Format all dates as dd-MMM-yyyy.\n"
        "• Set missing entity values as null.\n"
        "• For 'model/variant', split on '/' and assign separately.\n"
        "• Do not mix values from different sections; analyze smartly.\n"
        "• For 'bgroup', always set value to 'landmark'.\n"
        "• paOwner = value for PA cover for Owner Driver under PA Benefit.\n"
        "• Do not include Rs or other currency symbols.\n"
        "• Only output the extracted JSON in the given schema. No other text.\n"
        "• For pospName,pospPAN,pospAdhaar check for a section 'POSP INFORMATION AKA PARTNER DETAILS' and take correct values smartly.\n"
        "*Strictly* pospName *cannot* be LANDMARK INSURANCE BROKERS PRIVATE LIMITED.\n"
        "• Understand which field comes from which section.\n"
        "• For email and phone number of customer give null.\n"
        "• Distinguish properly between OD and third party amounts.\n"
        "• Convert all numeric values to integers."
        "• *Strictly* for vehicleCCOrGVW just give the numeric value (remove units/suffixes).\n\n"
        "Note: 'businessLockedAt' check for the business center or servicing branch city — not the RTO or registration location. RTO-related information must be ignored for this field."
        "Content of the policy document:\n"
        f"{pdf_text}\n\n"
        "Follow this JSON schema exactly:\n"
        f"{data_json_str}"
    )

    ai_message = llm.invoke(prompt_text)
    result = getattr(ai_message, "content", str(ai_message)).strip()

    # Clean up markdown formatting if present
    if result.startswith("```"):
        result = result.replace("```json", "").replace("```", "").strip()

    
    r1 = json.loads(result)


    # Add region if customer city found
    customercity = r1['response']['data'].get('customerCity')
    if customercity:
        region = lookup_region(customercity, df_city_region)
        if region:
            r1['response']['data']['customerRegion'] = region

    # Add vehicle details if thirdParty is numeric
    third_party_value = r1['response']['data'].get('thirdParty')
    if third_party_value:
        try:
            tp_premium = float(third_party_value)
            vehicle_details = lookup_vehicle_details(tp_premium, df_tf_premium, df_tp_premium)
            if vehicle_details:
                r1['response']['category'] = vehicle_details['category']
                r1['response']['data'].update(vehicle_details)
        except ValueError:
            passr1_clean = remove_nulls(result)
    r1_clean = remove_nulls(r1)
    data_fields = r1_clean.get('response', {}).get('data', {})
    filled_fields = sum(1 for v in data_fields.values() if v not in [None, "", " ", "null", "na", "n/a", "NA", "N/A"])
    r1_clean['response']['count'] = filled_fields
    r1_clean['response']['data']['tariff'] = ""
    print(filled_fields)

    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Headers': '*',
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Methods': '*'
        },
        'body': json.dumps(r1_clean)
    }