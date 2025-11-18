import base64
import boto3
import fitz
from langchain_aws.chat_models import ChatBedrock
import json
from utils.response_utils import process_response_data
from utils.auth_utils import *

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
response = s3_client.get_object(Bucket='landmark-policy-data', Key='json_format.json')
json_data = response['Body'].read().decode('utf-8')
data = json.loads(json_data)
data_json_str = json.dumps(data)



def lambda_handler(event, context):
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

    if 'body' not in event:
        return {
            'statusCode': 400,
            'body': json.dumps({'error': 'Missing PDF content'})
        }

    file_content = base64.b64decode(event['body'])
    pdf_document = fitz.open(stream=file_content, filetype="pdf")
    pdf_text = ""
    for page in pdf_document:
        blocks = page.get_text("blocks")  # returns tuples (x0, y0, x1, y1, text, block_no, block_type)
        for b in blocks:
            pdf_text += b[4] + "\n"

    print("=== Extracted Text Preview ===")
    for line in pdf_text.split("\n"):
        if "TP" in line or "Third" in line or "third" in line:
            print(line)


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
        "• Often written together like: Engine/Chassis: Split them correctly: * FIRST value = engineNumber * SECOND value = chassisNumber"
        "• Do not mix values from different sections; analyze smartly.\n"
        "• paOwner = value for PA cover for Owner Driver under PA Benefit.\n"
        "• Do not include Rs or other currency symbols.\n"
        "• Only output the extracted JSON in the given schema. No other text.\n"
        "• For pospName,pospPAN,pospAdhaar check for a section 'POSP INFORMATION AKA PARTNER DETAILS' and take correct values smartly.\n"
        "*Strictly* pospName *cannot* be LANDMARK INSURANCE BROKERS PRIVATE LIMITED.\n"
        "• Understand which field comes from which section.\n"
        "• Distinguish properly between OD and third party amounts.\n"
        "• Convert all numeric values to integers."
        "• *Strictly* For 'thirdParty', extract ONLY the value directly next to the label 'Basic TP Premium' or 'Basic Third Party Premium'. Ignore any 'TP Total', 'TOTAL PREMIUM', or combined totals."
        "• *Strictly* for vehicleCCOrGVW just give the numeric value (remove units/suffixes).\n\n"
        """Note: For businessLockedAt:**
    - Find city from "Servicing Branch:" OR "Business Center:" OR "Issue Office:" OR "Issued by branch:"
    - Extract ONLY the city name
    - IGNORE RTO location - this is NOT businessLockedAt
    - IGNORE vehicle registration location
    -  Look for office/branch location where policy was issued"""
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
    print(r1)
    r1_clean = process_response_data(r1,pdf_text)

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