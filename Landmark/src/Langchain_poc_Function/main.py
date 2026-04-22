import base64
import boto3
import fitz
from json_repair import repair_json
from datetime import datetime
from langchain_aws.chat_models import ChatBedrock
import json
import pytz
from utils.response_utils import process_response_data
from utils.text_extractor_utils import *
from utils.pdfextractor import *
from utils.tracker import *
import re

def get_request_body(event):
    """
    Extract request body from different AWS Lambda event formats:
    - API Gateway (REST API)
    - API Gateway (HTTP API) 
    - Function URL
    - Direct invocation
    """
    body_content = event.get('body', '')
    
    # Handle base64 encoding (common in API Gateway)
    if event.get('isBase64Encoded', False) and body_content:
        try:
            body_content = base64.b64decode(body_content).decode('utf-8')
        except Exception:
            pass  # If decode fails, use original content
    
    return body_content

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
TRACKING_BUCKET = 'smart-policy-bucket'
TRACKING_FILE_KEY = 'tracking/vehicle_processing_records.xlsx'
# Load from S3
response = s3_client.get_object(Bucket='smart-policy-bucket', Key='json_format.json')
json_data = response['Body'].read().decode('utf-8')
data = json.loads(json_data)
data_json_str = json.dumps(data)
#print(data_json_str)


def lambda_handler(event, context):
    if event.get('requestContext', {}).get('http', {}).get('method') == 'OPTIONS':
        return {
            'statusCode': 200,
            'headers': {
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'POST, OPTIONS',
                'Access-Control-Allow-Headers': 'content-type',
            },
            'body': ''
        }

    print("***********Process Initiated**********")
    print("Event received:", json.dumps(event, default=str))
    
    process_start = datetime.now(ist)
    policy_number = None
    company = None
    input_tokens = 0
    output_tokens = 0

    # Handle both API Gateway and Function URL formats
    body_content = get_request_body(event)
    
    if not body_content:
        return {
            'statusCode': 400,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Headers': '*',
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': '*'
            },
            'body': json.dumps({'error': 'Missing PDF content in body'})
        }
    
    try:
        # Try to decode as base64 (PDF content)
        file_content = base64.b64decode(body_content)
    except Exception as e:
        return {
            'statusCode': 400,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Headers': '*',
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': '*'
            },
            'body': json.dumps({'error': f'Invalid base64 content: {str(e)}'})
        }
           
    
    # Hybrid PDF text extraction approach for maximum accuracy across various PDF formats 
    pdf_document = fitz.open(stream=file_content, filetype="pdf")
    page_texts = []
    
    for page in pdf_document:
        
        # Get text with layout preserved
        #text = page.get_text("text", sort=True)  # sort=True helps with reading order
        
        page_dict = page.get_text("dict")
        blocks = page_dict["blocks"]

        page_text = ""

        for block in blocks:
            if block["type"] == 0:  # text block
                for line in block["lines"]:
                    for span in line["spans"]:
                        page_text += span["text"]
                    page_text += "\n"
                page_text += "\n"

        page_texts.append(page_text)

        pdf_raw_text="\n\n=== PAGE BREAK ===\n\n".join(page_texts)


    
    company, pages_required = detect_company_from_text(pdf_raw_text, df_tf_page)

    # Step 2: Fallback to header-based detection
    if not company:
        company, pages_required = detect_company_name(pdf_document, df_tf_page)

    print("Detected company:", company)
    print("policy pages:", pages_required)
    # businesscity = get_city_context(pdf_text)

    # tp_context = get_third_party_context(pdf_text, company)
    # valid_pages = get_valid_pages(pages_required, pdf_document)
    # required_text = extract_text_without_footer(pdf_document, valid_pages)

    # # Normalize text
    # required_text = normalize_pdf_text(required_text)


    extracted = extract_pdf_robust(file_content,pages_required)

    required_text = clean_extracted_text(
        extracted,
        normalize=True,              # Fix "P o l i c y" -> "Policy"
        remove_headers=False,         # Remove repeating headers/footers 
        min_occurrences=2            # Line must repeat 2+ times to be removed
    )
    businesscity = get_city_context(required_text)

    tp_context = get_third_party_context(required_text, company)

    # Write to S3 for debugging
    # s3_client.put_object(
    #     Bucket='landmark-policy-data',
    #     Key='debug/pdf_text.txt',
    #     Body=pdf_text.encode('utf-8')
    # )

    # s3_client.put_object(
    #     Bucket='landmark-policy-data',
    #     Key='debug/required_text.txt',
    #     Body=required_text.encode('utf-8')
    # )

    # print("Files written to S3 - debug folder")

    # Build prompt and invoke via LangChain ChatBedrock
    prompt_text = (
        "You are an expert insurance document parser."
        "You are given the extracted text of a Vehicle Insurance Policy document."
        "Given the content of a policy document, extract the following entities using the JSON schema strictly. "
        "Follow all instructions exactly.\n\n"

        "Instructions:\n"
        "•Do not normalize values.\n"
        "Do not assume values.\n"
        "• Format all dates as dd-MMM-yyyy.\n"
        "The text beside each key is ONLY a hint to help you search.\n"
         "NEVER return the hint text as the value.\n"
        "• Set missing entity values as null.\n"
        "• For 'model/variant', split on '/' and assign separately.\n"
        "•'grossPremium' = premium with tax; "
        "• totalOD = total OD or total own damage premimum"
        "• Engine/Chassis often written together like: Engine/Chassis: FIRST = engineNumber, SECOND = chassisNumber.\n"
        "• Do not mix values from different sections.\n"
        "• Do not include Rs or other currency symbols.\n"
        "• Strictly Convert all numeric values to integers.Do not include commas\n"
        "• Only output the extracted JSON in the given schema. No other text.\n"
        "• 'passanger'= premimum for passenger"
        "• For 'vehicleCCOrGVW': If the Vehicle is Commercial then give GVW else give CC. Give just the numeric value strictly dont give the suffix like 'CC'or 'KG'etc.\n\n"
        "• EXCLUDE any numeric value that appears on the same line or adjacent lines with any of these keywords (case-insensitive): cng, lpg, kit, accessory, accessories, liability kit, cng/lpg, retrofit, cylinder"
        "• When in doubt, prefer to EXCLUDE a value rather than incorrectly include an accessory charge."
        "• Distinguish properly between OD and third-party premiums.\n"
        "• sumAssured: it is the vehicle IDV\n"

        "Rules for POSP INFORMATION \n"
        "• For POSP name, pan, Aadhar Extract these values only if given explicitly with the header as POSP Details in the text do not infer it.\n"
        "• POSP name cannot be Landmark unless explicitly mentioned under the POSP\n"
        "• DO NOT consider Landmark as POSP if given as Agent or Broker or Partner\n" 

        "Rules for payment related details:\n"
        "• chequeDate: extract from labels such as \"Cheque Date\", \"Instrument Date\", or \"Transaction Date\" or \"Receipt Date\"."
        "• chequeNumber: extract from labels such as \"Cheque Number\", \"Inst./Ref No\", \"Transaction No\", or \"Reference No\" or \"Cheque/Transation No\"."
        "• instrPaymentMode: extract from labels such as \"Instrument Type\" or \"Payment Mode\"."

        "Rules for paOwner:\n"
        "CRITICAL: Extract ALL numeric premium values for 'PA cover – Owner Driver' or 'PA to Owner Driver'.\n"
        "• Year-wise breakup: If premiums are shown for multiple years (e.g., 500, 500, 500), return ALL values as a list.\n"
        "• Single value: If only one premium amount is shown (not year-wise), return that single value.\n"
        "• Key point: Multiple identical values mean year-wise breakup, NOT duplication. Return all of them.\n"
        "• Set paOwner = null if the cover shows: 'No', '0', 'Not Opted', 'NA', blank, or missing.\n"
        "• ONLY extract PA Owner Driver premiums. NEVER extract:\n"
        "  - Liability/TP premiums\n"
        "  - PA for passengers, paid drivers, unnamed passengers, cleaners, helpers\n"
        "  - PA totals or summaries\n"
        "  - Statutory amounts (1500000, 150000) unless they are actual premiums\n"

        "Rules for basicthirdParty: \n"
        #f"context for reference {tp_context}\n"
        "CRITICAL: Extract the basic third party or basic liability premium\n"
        "• Year-wise breakup: If TP premiums are shown for Year 1, Year 2, Year 3, return ALL values as a list.\n"
        "• Single value: If only one TP premium is shown (not year-wise), return that single basic value.\n"
        "• SOURCE: ONLY extract from rows explicitly labeled 'Basic Prem.', 'Basic TP Premium', 'Basic Third Party Liability' ,'Basic Liability' in the Liability or third party Premium table.\n"
        "• NEVER extract from:\n"
        "  - Proposal transcripts, questionnaires, underwriting questions\n"
        "  - Narrative text mentioning 'Premium for Liability coverage'\n"
        "• STRICTLY EXCLUDE any row containing:- 'Paid Driver', 'Commercial', 'Use of'\n"
        "• STRICTLY EXCLUDE - 'Total liability premium','Total' , 'TP Total', 'Total Rounded Off'\n"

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
        "- Extract only if an explicit label exists such as \"TOTAL ADD ON PREMIUM\", \"TOTAL ADD-ON PREMIUM\", \"Total Add On Premium\", or a clearly defined table row showing the total add-on premium.\n"
        "- Do NOT compute addonOD by subtracting or doing arithmetic; only use an explicitly labeled value.\n"
        "- If the label or numeric value is missing or unclear, set addonOD to null.\n\n"

        "Rules for businessLockedAt:\n"
        f"- Extract ONLY the city from this context:{businesscity}\n"
        "- Priority order (apply strictly):\n"
        "    1. 'Issue Office' or 'Issued by Branch' (highest priority)\n"
        "    2. 'Policy Issuing Branch'\n"
        "    3. 'Business Center' or 'Servicing Branch'\n"
        "    4. GSTIN address city (only if none of the above exist)\n"
        
        " Other liabilty premimum : any additional premimum for , paid drivers, cleaners, helpers etc.\n"
        
        "Rules for customerGstin and customerPanNo:\n"
        "• Extract ONLY if there is an explicit mention of these values as customer details.\n"
        "• Do not extract any companies or branches gstin or pan."

        "Rules for customerAddress:\n"
            "- Extract the customer or the policy holder's address."
            "- STRICTLY Do NOT extract from GSTIN address or business branch addresses."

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
        f"{required_text}\n\n"

        "Follow this JSON schema exactly:\n"
        f"{data_json_str}\n"
    )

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
    result = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', result)
    result = re.sub(r'(?<=\d),(?=\d)', '', result)
    # result = re.sub(
    #     r'(?<=: ")(.+?)(?="[,\n}])',
    #     lambda m: m.group(0).replace('"', '\\"') if '"' in m.group(0) else m.group(0),
    #     result, flags=re.DOTALL
    # )
    
    print(result)
    try:
        r1 = json.loads(result)
    except json.JSONDecodeError:
        r1 = json.loads(repair_json(result))
    data = r1["response"]["data"]
    # Extract policy number
    policy_number = data.get("policyNo", "N/A")
    
    data=r1["response"]["data"]
    if isinstance(data.get("basicthirdParty"), list):
        items = data["basicthirdParty"]

        # ---- Parse numerics safely ----
        filtered_numeric = []
        for x in items:
            try:
                filtered_numeric.append(float(x))
            except:
                pass

        tp_years = r1["response"]["data"].get("tpYears")
        tp_value = ""

        # ------------------------------------------------
        # 1️⃣ Breakup logic for 3 / 5 years (small TP)
        # ------------------------------------------------
        if tp_years in (3, 5) and len(filtered_numeric) == tp_years:
            vals = [v for v in filtered_numeric if v < 2000]

            if len(vals) == tp_years:
                max_v = max(vals)
                min_v = min(vals)

                # Consistency / variance check
                if min_v >= 0.6 * max_v:
                    tp_value = sum(vals)

        # ------------------------------------------------
        # 2️⃣ Fallback: small TP values (400–999)
        # ------------------------------------------------
        if not tp_value:
            small_vals = [v for v in filtered_numeric if 400 <= v < 2000]
            if small_vals:
                tp_value = sum(small_vals)

        # ------------------------------------------------
        # 3️⃣ Fallback: large identical TP values (>= 1000)
        # ------------------------------------------------
        if not tp_value:
            large_vals = [v for v in filtered_numeric if v >= 2000]
            if large_vals and len(set(large_vals)) == 1:
                tp_value = large_vals[0]   # take only one

        # ------------------------------------------------
        # 4️⃣ Assign final value
        # ------------------------------------------------
        r1["response"]["data"]["basicthirdParty"] = tp_value if tp_value else ""

    if isinstance(data["paOwner"], list):
        if len(data["paOwner"])>0:
            r1["response"]["data"]["paOwner"]= sum(float(x) for x in data["paOwner"])
        elif len(data["paOwner"])==0:
            r1["response"]["data"]["paOwner"]= ""
    r1_clean = process_response_data(r1,pdf_raw_text,required_text,file_content,company,tp_context)
    if r1_clean.get("response").get("data"):
        r1_data=r1_clean.get("response").get("data")
        for key in ["OD_Years", "TP_Years"]:
            r1_data.pop(key, None)
        r1_data["amount"]=r1_data["grossPremium"]
    print(r1_clean)
    final= json.dumps(r1_clean)
    print(final)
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
