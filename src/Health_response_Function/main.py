import base64
import boto3
from langchain_aws.chat_models import ChatBedrock
import json
import re
from botocore.exceptions import ClientError
from utils.auth_utils import *
from utils.data_cleaning_utils import *
from utils.response_utils import *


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

# Load from S3
response = s3_client.get_object(Bucket='landmark-policy-data', Key='health1.json')
json_data = response['Body'].read().decode('utf-8')
data = json.loads(json_data)
data_json_str = json.dumps(data)
#print(data_json_str)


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
        You are an expert insurance document parser.
        You are given the extracted text of a Health Insurance Policy document.
        Given the content of a policy document, extract the following entities using the JSON schema given strictly. 
        Follow all instructions exactly.\n\n

        CORE INSTRUCTIONS:
        1. Do not normalize or transform values—extract as written
        2. Do not assume missing information—leave as null
        3. Date Format: dd-MMM-yyyy
        4. All missing values: null

        INSURED DETAILS EXTRACTION:
        - InsuredAnyMedicine: List all Pre-existing Diseases (PED) if mentioned; otherwise null
        - InsuredMedicalRequire: "1" if PED exists, "0" if absent
        - InsuredBP: "1" if mentioned/documented, "0" otherwise
        - InsuredDiabetes: "1" if mentioned/documented, "0" otherwise
        - InsuredMedicine: "1" if any medications referenced, "0" otherwise
        - InsuredOperation: "1" if surgical history documented, "0" otherwise

        POSP (Point of Service Provider) DETAILS:
        - Extract only if explicitly stated in document
        - Leave null if not mentioned

        TAX DETAILS:
        - Sum all applicable taxes (CGST, SGST, UGST, GST, etc.)
        - Report as single consolidated amounts for tax and percent

        CHEQUE/PAYMENT DETAILS (ChqAmount, ChqDate, ChqMode, ChqNo):
        - Extract from payment, transaction, or receipt sections only
        - ChqAmount: Numerical value
        - ChqDate: dd-MMM-yyyy format
        - ChqMode: Payment method as stated
        - ChqNo: payment or transaction number\n

        -IDV is the sumassured in the insurance\n

        BUSINESSLOCKEDAT:
        - For BusinessLockAt give the city of the policy serving or issuing office.\n

        PYPINSCOMPANY & PYPPOLICYNO:
        - for PYPInsCompany give the previous policy company name else null.
        - for PYPPolicyNo give previous policy number else null.


        Content of the policy document:
        {text}

        Follow this JSON schema exactly:
        {data_json_str}
        """
    )
    #print(prompt_text)
    ai_message = llm.invoke(prompt_text)
    result = getattr(ai_message, "content", str(ai_message)).strip()
    usage = ai_message.response_metadata.get("usage", {})
    print(usage)
    # Clean up markdown formatting if present
    if result.startswith("```"):
        result = result.replace("```json", "").replace("```", "").strip()
    match = re.search(r'\{.*\}', result, re.DOTALL)
    if not match:
        raise ValueError("No JSON object found in model response")
    result = match.group(0)
    print(result)
    r1 = json.loads(result)
    #print(r1)
    r1_clean = process_response_data(r1,text,company)
    
    print(r1_clean)
    final= json.dumps(r1_clean)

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
