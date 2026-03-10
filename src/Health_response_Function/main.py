import base64
import boto3
from langchain_aws.chat_models import ChatBedrock
import json
import re
import pytz
from botocore.exceptions import ClientError
from utils.auth_utils import *
from utils.data_cleaning_utils import *
from utils.response_utils import *
from utils.tracker import *


def read_text_from_s3(bucket, key):
    try:
        response = s3_client.get_object(
            Bucket=bucket,
            Key=key
        )
        text = response['Body'].read().decode('utf-8')
        return True, text

    except ClientError as e:
        error_code = e.response['Error']['Code']

        if error_code == 'NoSuchKey':
            return False, f"File not found in S3: s3://{bucket}/{key}"

        elif error_code == 'NoSuchBucket':
            return False, f"S3 bucket does not exist: {bucket}"

        elif error_code == 'AccessDenied':
            return False, "Access denied while reading from S3"

        else:
            return False, f"S3 error occurred: {str(e)}"

    except Exception as e:
        return False, f"Unexpected error while reading S3 file: {str(e)}"


# Initialize AWS clients
s3_client = boto3.client("s3")
# bedrock = boto3.client(service_name='bedrock', region_name='ap-south-1')
bedrock_runtime = boto3.client(service_name='bedrock-runtime', region_name='ap-south-1')

llm = ChatBedrock(
    client=bedrock_runtime,
    model_id="anthropic.claude-3-haiku-20240307-v1:0",
    temperature=0,
    model_kwargs={"max_tokens": 8000}
)
ist = pytz.timezone('Asia/Kolkata')
TRACKING_BUCKET = 'landmark-policy-data'
TRACKING_FILE_KEY = 'tracking/health_processing_records.xlsx'
# Load from S3
response = s3_client.get_object(Bucket='landmark-policy-data', Key='health1.json')
json_data = response['Body'].read().decode('utf-8')
data = json.loads(json_data)
data_json_str = json.dumps(data)
#print(data_json_str)
ist = pytz.timezone('Asia/Kolkata')

def lambda_handler(event, context):
    print("***********Process Initiated**********")
    # Authentication
    if 'headers' not in event or 'Authorization' not in event['headers']:
        return {
            'statusCode': 401,
            'body': 'Unauthorized Missing Credentials'
        }

    auth_header = event['headers']['Authorization']
    success, message = authenticate_user(auth_header)

    if not success:
        return {
            "statusCode": 401,
            "body": json.dumps({"error": message})
        }

    success, result = read_text_from_s3(
        bucket="landmark-policy-data",
        key="health_extracted_text.txt"
    )

    if not success:
        return {
            "statusCode": 404,
            "body": json.dumps({
                "error": "PDF text has not been generated yet."
            })
        }

    text = result
    # Extract company name using regex from metadata header only
    start_time = re.search(r"starttime:\s*(.+)", text)
    if start_time:
        process_start = start_time.group(1).strip()
        print(process_start)

    policy_number = None
    company = None
    input_tokens = 0
    output_tokens = 0

    metadata_section = re.search(
        r'DOCUMENT METADATA\s*={10,}\s*(.+?)\s*={10,}',
        text,
        re.DOTALL
    )

    company = None

    if metadata_section:
        metadata_text = metadata_section.group(1)
        
        company_match = re.search(r'Company:\s*(.+?)(?:\n|$)', metadata_text)
        company = company_match.group(1).strip() if company_match else None

    print("Retrieved company:", company)
    # Build prompt and invoke via LangChain ChatBedrock
    prompt_text = (f"""
        You are an expert insurance document parser.\n
        You are given the extracted text of a Health Insurance Policy document.\n
        Given the content of a policy document, extract the following entities using the JSON schema given strictly.\n 
        Follow all instructions exactly.\n\n

        CORE INSTRUCTIONS:\n
        1. Do not normalize or transform values—extract as written\n
        2. Do not assume missing information—leave as null\n
        3. Do NOT guess, infer, or transform values.\n
        4. Date Format: dd-MMM-yyyy for all date fields.\n
        5. All missing values: null\n

    CLIENT ADDRESS EXTRACTION:
    - Extract the address of the policy holder.
    - The policy holder’s address may be labeled as Insured Address, Proposer Address, or similar variations.
    - If the policy holder’s address is not explicitly mentioned, use the Correspondence Address or Mailing Address.\n
    

    INSURED DETAILS EXTRACTION:
    - Extract insured details only from sections that clearly belong to insured members.
    - Consider Pre-Existing Diseases (PED) only if they are explicitly mentioned for an insured person.

    Field Rules:
    - InsuredAnyMedicine:
    Extract the listed Pre-Existing Diseases (PED) exactly as mentioned for the insured member.
    If no PED is explicitly stated for the insured, return null.

    - InsuredMedicalRequire:
    Return "1" if any PED is explicitly documented for the insured member.
    Return "0" if no insured-specific PED information is present.

    - InsuredBP:
    Return "1" only if Blood Pressure or Hypertension is explicitly mentioned under insured PED details.
    Otherwise return "0".

    - InsuredDiabetes:
    Return "1" only if Diabetes (Type 1, Type 2, or unspecified) is explicitly mentioned under insured PED details.
    Otherwise return "0".

    - InsuredMedicine:
    Return "1" only if any current or past medicines/medications are explicitly mentioned under insured PED details.
    Otherwise return "0".

    - InsuredOperation:
    Return "1" only if any surgeries or operations are explicitly mentioned under insured PED details.
    Otherwise return "0".


        TAX DETAILS:
        - Sum all applicable taxes (CGST, SGST, UGST, GST, etc.)\n
        - Report as single consolidated amounts for tax and percent\n

        CHEQUE/PAYMENT DETAILS (ChqAmount, ChqDate, ChqMode, ChqNo):\n
        - Extract from payment, transaction, instrument , invoice or receipt details only\n
        - Extract only if explicitly given. Do not infer or guess.\n
        - ChqAmount: It is the Gross or the total premimum including taxes\n
        - ChqDate: it is the payment or transaction or reciept date in dd-mmm-yyyy format.\n
        - ChqMode: it is the mode of Payment.Extract ChqMode ONLY if explicitly labeled as:"Mode of Payment", "Payment Mode", "Instrument Type", "Transaction Mode",etc.\n
        - ChqNo: payment or transaction number\n

        -IDV is the Base sum Insured or sum Insured.\n
        -Code it is the intermidiary code.\n
        -ExpiryDate it is the policy end date.\n
        - Nominee Age is the persons age if given explicitly. Must NOT be a date or date-like string\n

        POLICY ISSUING CITY/POLICY SERVICING CITY/PLACE OF SUPPLY:
        - Strictly Extract only the city name in these values.
        - DO NOT give complete addresses or the pincodes or anything appeneded with the city.\n

        PYPINSCOMPANY & PYPPOLICYNO:\n
        - for PYPInsCompany give the previous policy company name else null.\n
        - for PYPPolicyNo give previous policy number else null.\n


        Content of the policy document:\n
        {text}

        Follow this JSON schema exactly:\n
        {data_json_str}
        """
    )
    #print(prompt_text)
    ai_message = llm.invoke(prompt_text)
    result = getattr(ai_message, "content", str(ai_message)).strip()
    usage = ai_message.response_metadata.get("usage", {})
    input_tokens = usage.get('prompt_tokens', 0)
    output_tokens = usage.get('completion_tokens', 0)
    # Clean up markdown formatting if present
    if result.startswith("```"):
        result = result.replace("```json", "").replace("```", "").strip()
    match = re.search(r'\{.*\}', result, re.DOTALL)
    if not match:
        raise ValueError("No JSON object found in model response")
    result = match.group(0)
    #print(result)
    r1 = json.loads(result)
    print(r1)
    r1_clean = process_response_data(r1,text,company)
    policy_number =r1_clean['data'].get("PolicyNo", "N/A")
    print(r1_clean)
    final= json.dumps(r1_clean)

    process_end = datetime.now(ist)
    tracking_record = {
        'date': process_start,
        'start_time': process_start,
        'end_time': process_end,
        'policy_number': policy_number if policy_number else "N/A",
        'company': company if company else "Unknown",
        'input_tokens': input_tokens,
        'output_tokens': output_tokens
    }
    
    log_processing_to_excel(TRACKING_BUCKET, TRACKING_FILE_KEY, tracking_record)

    # Delete the file from S3
    try:
        s3_client.delete_object(
            Bucket="landmark-policy-data",
            Key="health_extracted_text.txt"
        )
        print("S3 file deleted successfully")
    except Exception as e:
        print(f"Error deleting S3 file: {str(e)}")
    
    print("***********Process Completed**********")
                    
    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Headers': '*',
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Methods': '*'
        },
        'body': final

    }
