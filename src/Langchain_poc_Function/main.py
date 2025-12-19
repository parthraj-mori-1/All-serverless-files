import base64
import boto3
import fitz
from langchain_aws.chat_models import ChatBedrock
import json
from utils.response_utils import process_response_data
from utils.auth_utils import *
import re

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
    pdf_text = pdf_text.replace('"', "'")
    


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
        "*Strictly* 'amount' = premium without tax(SGST+CGST); "
            "'grossPremium' = premium with tax; "
            "if Tax(serviceTaxAmt) exists then amount ≠ grossPremium; "
            "amount = grossPremium - serviceTaxAmt.\n"
        "• Engine/Chassis often written together like: Engine/Chassis: FIRST = engineNumber, SECOND = chassisNumber.\n"
        "• Do not mix values from different sections.\n"
        "• For 'paOwner': Extract List of ALL numeric values specifically listed for 'PA cover – Owner Driver' or 'PA to Owner Driver'. If the values are 'No', '0', 'Not Opted', 'NA', missing, or the cover is not opted, set paOwner = null. Ignore PA passenger, PA paid driver, PA unnamed pax, any PA totals, and ignore template CSI/benefit amounts (e.g., 1500000) unless explicitly shown as opted with a premium.\n"
        "• Do not include Rs or other currency symbols.\n"
        "• Only output the extracted JSON in the given schema. No other text.\n"
        "• For pospName,pospPAN,pospAdhaar: Identify using the section "
        "'POSP INFORMATION AKA PARTNER DETAILS'. "
        "*Strictly* pospName cannot be LANDMARK INSURANCE BROKERS PRIVATE LIMITED.\n"
        "• Convert all numeric values to integers.\n"
        "• Distinguish properly between OD and third-party premiums.\n"

        "*Strict Rules* for 'thirdParty': \n"
        "•Extract list of numeric values ONLY from 'Basic Prem.' or 'Basic TP Premium'or'Basic Third Party Liability' column, never take from 'Premium for Liability coverage'. "
        "•Return every occurrence exactly as it appears. Do NOT deduplicate, merge, sum, or reduce"
        "•Do NOT use totals like 898, TP Total, Total (Rounded Off), etc.\n"
        "• Do NOT extract values from the proposal transcript, such as 'Premium for Liability coverage, quoted and agreed upon', questionnaire items, underwriting questions, or any values outside the Schedule of Premium table.\n"
        "• EXCLUDE any numeric value that appears on the same line or adjacent lines with any of these keywords (case-insensitive): cng, lpg, kit, accessory, accessories, liability kit, cng/lpg, retrofit, cylinder, less, reduction"
        "• When in doubt, prefer to EXCLUDE a value rather than incorrectly include an accessory charge.\n\n"
        
        "For 'vehicleCCOrGVW': give only the numeric value (remove units).\n\n"

        "Rules for Add-ons:\n"
        "For each addon field below, follow these exact rules — do NOT guess or infer. Only set values when a clear, explicit match exists in the policy text. If no explicit match is found, set null.\n\n"

        "Rules for boolean addon fields (addonConsumable, addonEmergencyTransport, addonEngineProtector, addonKeyCover, addonNCBProtector, addonPersonalBelongings, addonR2I, addonRSA, addonTyreCover):\n"
        "- Set the field to \"YES\" only if the policy text contains the addon name (exact or case-insensitive) AND either:\n"
        "    a) A numeric premium amount appears on the same line or nearby line for that addon, OR\n"
        "    b) The addon name appears in a named table such as \"Add-on\", \"Add on\", \"Add-on Premium\", \"Add On Premium\", etc., and the corresponding table row exists.\n"
        "- Examples that qualify:\n"
        "    • \"Engine Protector 250.00\"\n"
        "    • \"Engine Protector Premium: 250\"\n"
        "    • \"Add-on: Key Cover - Premium 50\"\n"
        "    • A detailed add-on table where the specific addon appears as a row.\n"
        "- Do NOT set \"YES\" if the addon appears only in a general sentence without a premium (e.g., \"No Key Cover included\", \"Key cover not opted\").\n"
        "- If the text explicitly says \"Not Applicable\", \"NA\", \"Nil\", \"Nil Dep\", treat the value as null.\n"
        "- If the model is not fully certain, set null.\n\n"

        "Rule for addonNilDepreciation:\n"
        "- Set \"YES\" only if the text contains \"Nil Depreciation\", \"Nil Dep\", \"Nil-Depreciation\", or \"Parts Depreciation\" AND an associated premium/table row exists.\n"
        "- Otherwise set null.\n\n"

        "Rule for addonOD:\n"
        "- This must be a numeric integer (no currency symbols).\n"
        "- Extract only if an explicit label exists such as \"TOTAL ADD ON PREMIUM\", \"TOTAL ADD-ON PREMIUM\", \"Total Add On Premium\", or a clearly defined table row showing the total add-on premium.\n"
        "- Remove commas and currency symbols before converting to integer.\n"
        "- Do NOT compute addonOD by subtracting or doing arithmetic; only use an explicitly labeled value.\n"
        "- If the label or numeric value is missing or unclear, set addonOD to null.\n\n"

        "Rules for businessLockedAt:\n"
        "- Extract ONLY the city where the policy was issued.\n"
        "- Priority order (apply strictly):\n"
        "    1. 'Issue Office' or 'Issued by Branch' (highest priority)\n"
        "    2. 'Policy Issuing Branch'\n"
        "    3. 'Business Center' or 'Servicing Branch'\n"
        "    4. GSTIN address city (only if none of the above exist)\n"
        "- NEVER extract city from Communication Address, Mailing Address, Residential Address, Registered Office, or the Insured’s personal/company address.\n"
        "- NEVER extract RTO location.\n"
        "- NEVER extract vehicle registration location.\n"
        "- If No Citry found then Make it null.\n"
        "- If multiple cities appear, use the FIRST matching city according to the priority list, not based on position in the text.\n\n"

        "Rules for OD_Years and TP_Years:\n"
        "- Determine years covered for Own Damage (OD) and Third Party (TP).\n"
        "- If OD states '1 Year', 'OD Cover: 1 Year', or OD expiry is 1 year from start → OD_Years = 1.\n"
        "- If TP states 'TP Policy: 3 Years' or expiry is 3 years from start → TP_Years = 3.\n"
        "- If TP period dates are given (FROM and TO), calculate the difference: "
        "Example: 14-08-2025 to 13-08-2026 = 1 year → TP_Years = 1.\n"
        "- If written 'OD Cover: Not Applicable' or 'TP Policy: Not Applicable' → set null.\n"
        "- If OD shows 'OD NA', 'Own Damage NA', 'Total Own Damage NA', or NA anywhere → OD_Years = null.\n"
        "- If policy type is 'Liability Only Policy' and OD is NA → OD_Years = null.\n"
        "- Never assume OD_Years = 1 by default.\n"
        "- If OD/TP cannot be inferred clearly → set null.\n"


        "Content of the policy document:\n"
        f"{pdf_text}\n\n"

        "Follow this JSON schema exactly:\n"
        f"{data_json_str}\n"

        "Add two more keys at the end of the JSON:\n"
        "• OD_Years\n"
        "• TP_Years\n"
    )

    ai_message = llm.invoke(prompt_text)
    result = getattr(ai_message, "content", str(ai_message)).strip()

    # Clean up markdown formatting if present
    if result.startswith("```"):
        result = result.replace("```json", "").replace("```", "").strip()
    match = re.search(r'\{.*\}', result, re.DOTALL)
    if not match:
        raise ValueError("No JSON object found in model response")
    result = match.group(0)
    print(result)
    r1 = json.loads(result)
    print(r1)
    data=r1["response"]["data"]
    if isinstance(data.get("thirdParty"), list):
        items = data["thirdParty"]

        if len(items) > 0:
            filtered = []
            for x in items:
                try:
                    val = float(x)
                    # skip 1–2 digit numbers (0 to 99 inclusive)
                    if val >= 257:
                        filtered.append(val)
                except:
                    # ignore non-numeric
                    pass

            if filtered:
                r1["response"]["data"]["thirdParty"] = sum(filtered)
            else:
                r1["response"]["data"]["thirdParty"] = ""
        else:
            r1["response"]["data"]["thirdParty"] = ""
    if isinstance(data["paOwner"], list):
        if len(data["paOwner"])>0:
            r1["response"]["data"]["paOwner"]= sum(float(x) for x in data["paOwner"])
        elif len(data["paOwner"])==0:
            r1["response"]["data"]["paOwner"]= ""
    r1_clean = process_response_data(r1,pdf_text)
    if r1_clean.get("response").get("data"):
        r1_data=r1_clean.get("response").get("data")
        if r1_data["amount"]==r1_data["grossPremium"]:
            if r1_data["serviceTaxAmt"]:
                amount= r1_data["grossPremium"]-r1_data["serviceTaxAmt"]
                numbers = re.findall(r'\d[\d,]*\.?\d*', pdf_text)
                numbers = [int(float(num.replace(",", ""))) for num in numbers]
                near_values = [n for n in numbers if abs(n - amount) <= 4]
                if near_values:
                    r1_data["amount"]=near_values[0]
                    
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
