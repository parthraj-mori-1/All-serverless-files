import re
import json
import base64
import boto3
import fitz  # PyMuPDF

#--- AWS Configuration ---
ROLE_ARN = "arn:aws:iam::540757658793:role/landmark-gemma"
sts = boto3.client("sts")
assumed_role = sts.assume_role(
    RoleArn=ROLE_ARN,
    RoleSessionName="GemmaCrossAccountSession"
)

credentials = assumed_role["Credentials"]
bedrock = boto3.client(
    "bedrock-runtime", 
    region_name="ap-south-1", 
    aws_access_key_id=credentials["AccessKeyId"],
    aws_secret_access_key=credentials["SecretAccessKey"],
    aws_session_token=credentials["SessionToken"]
)

# --- Helper Functions ---
def find_relevant_page_from_text(pdf_text, predicted_engine=None, predicted_chassis=None):
    pages = pdf_text.split("=== PAGE BREAK ===")

    # Pass 1: strict match - keywords + engine/chassis values both present
    for i, page in enumerate(pages):
        page_upper = page.upper()
        if any(k in page_upper for k in ["ENGINE", "CHASSIS", "VIN"]):
            if predicted_engine and predicted_engine.upper() not in page_upper:
                continue
            if predicted_chassis and predicted_chassis.upper() not in page_upper:
                continue
            return i

    # Pass 2: fallback - just keywords, ignore engine/chassis value match
    for i, page in enumerate(pages):
        page_upper = page.upper()
        if any(k in page_upper for k in ["ENGINE", "CHASSIS", "VIN"]):
            return i

    # Pass 3: last resort - just engine or chassis value anywhere in doc
    if predicted_engine or predicted_chassis:
        for i, page in enumerate(pages):
            page_upper = page.upper()
            if predicted_engine and predicted_engine.upper() in page_upper:
                return i
            if predicted_chassis and predicted_chassis.upper() in page_upper:
                return i

    return None

def render_page_image(pdf_bytes, page_index, insurance_company=None, crop_keywords=None):
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = doc[page_index]
    
    # For Liberty (A2 size), crop to the region containing engine/chassis info
    if insurance_company and "liberty" in insurance_company.lower():
        # Search for keyword locations on the page
        keywords = crop_keywords or ["ENGINE", "CHASSIS", "VIN", "VEHICLE"]
        
        rects = []
        for keyword in keywords:
            areas = page.search_for(keyword, quads=False)
            rects.extend(areas)
        
        if rects:
            # Get bounding box of all keyword matches
            x0 = min(r.x0 for r in rects)
            y0 = min(r.y0 for r in rects)
            x1 = max(r.x1 for r in rects)
            y1 = max(r.y1 for r in rects)
            
            # Add padding around the found region
            padding = 60
            x0 = max(0, x0 - padding)
            y0 = max(0, y0 - padding)
            x1 = min(page.rect.width, x1 + padding)
            y1 = min(page.rect.height, y1 + padding)
            
            clip_rect = fitz.Rect(x0, y0, x1, y1)
            pix = page.get_pixmap(dpi=250, clip=clip_rect)
        else:
            # Fallback: render full page if keywords not found
            pix = page.get_pixmap(dpi=250)
    else:
        pix = page.get_pixmap(dpi=250)
    
    return base64.b64encode(pix.tobytes("png")).decode()
# --- Updated Gemma 3 Invocation ---
def call_mistral(image_b64):
    prompt="""
    You are an expert OCR extraction system.

    Task:
    Extract ONLY the following fields from the image:
    - Engine Number
    - Chassis Number
    - Vehicle Number

    Rules:
    - value can be splite into multiple lines so please check for it
    - sometimes single number or character may be in seprate line so don't forgot to add (ex . 4SPCR10APY60151 + 0 = 4SPCR10APY601510)
    - do not confuse between chassis and engine number
    - Return strictly in JSON format
    - Do NOT hallucinate
    - If value is missing, return null
    - Preserve exact text (no corrections)

    Output format:
    {
    "EngineNumber": "",
    "ChassisNumber": "",
    "VehicleNumber": ""
    }
    """

    # Mistral Large 2 with invoke_model
    body = {
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/jpeg;base64,{image_b64}"
                        }
                    },
                    {
                        "type": "text",
                        "text": prompt
                    }
                ]
            }
        ],
        "max_tokens": 1000,
        "temperature": 0.1
    }

    response = bedrock.invoke_model(
        modelId="mistral.ministral-3-14b-instruct",
        body=json.dumps(body)
    )
    # Parse response
    response_body = json.loads(response["body"].read())
    raw_text = response_body["choices"][0]["message"]["content"]
    print("RAW OUTPUT:\n", raw_text)
    print("\n" + "="*60 + "\n")

# Clean markdown code blocks if present
    cleaned_text = raw_text.strip()
    if cleaned_text.startswith("```"):
        # Remove markdown code blocks
        cleaned_text = re.sub(r'^```(?:json)?\s*', '', cleaned_text)
        cleaned_text = re.sub(r'\s*```$', '', cleaned_text)
        cleaned_text = cleaned_text.strip()

    # Extract JSON
    match = re.search(r'\{.*\}', cleaned_text, re.DOTALL)

    if match:
        try:
            data = json.loads(match.group())
            
            # Validation: Check if both values are identical (likely an error)
            if data.get("EngineNumber") == data.get("ChassisNumber") and data.get("EngineNumber"):
                print("⚠️  WARNING: Engine and Chassis numbers are identical!")
                print("   This usually means the model couldn't distinguish between them.")
                print("   Consider using a different model or improving the image quality.\n")
            else:
                print("✅ Successfully extracted different values for Engine and Chassis numbers\n")
                
        except json.JSONDecodeError as e:
            print(f"❌ JSON parse error: {e}")
            data = {"EngineNumber": None, "ChassisNumber": None}
    else:
        print("❌ No JSON found in response")
        data = {"EngineNumber": None, "ChassisNumber": None}

    print("✅ Extracted Data:")
    print(json.dumps(data, indent=2))

    # Token usage if available
    if "usage" in response_body:
        usage = response_body["usage"]
        print(f"\n📊 Token Usage:")
        print(f"   Prompt tokens:     {usage.get('prompt_tokens', 0):,}")
        print(f"   Completion tokens: {usage.get('completion_tokens', 0):,}")
        print(f"   Total tokens:      {usage.get('total_tokens', 0):,}")

    return data

# # Example of cleaning the JSON if the model includes Markdown blocks
# def clean_json_output(raw_text):
#     match = re.search(r'\{.*\}', raw_text, re.DOTALL)
#     return match.group(0) if match else raw_text


def zurich_recover_value(pdf_text, predicted_value, field_type="engine"):
    """
    Search pages 10-13 for predicted_value.
    If found, check if it continues further in the same line.
    If a longer alphanumeric sequence exists, return expanded value.
    Otherwise return original.
    """

    if not predicted_value:
        return predicted_value

    pages = pdf_text.split("=== PAGE BREAK ===")

    # Pages 10-13 (1-based numbering)
    search_range = [9, 10, 11, 12]  # zero-indexed

    predicted_clean = predicted_value.replace(" ", "").upper()

    for page_index in search_range:
        if page_index >= len(pages):
            continue

        page = pages[page_index].replace(",", " ")
        lines = page.splitlines()

        for line in lines:
            if predicted_clean in line.upper():

                # Extract continuous alphanumeric tokens
                tokens = re.findall(r'[A-Z0-9]+', line.upper())
                print(tokens)
                merged = "".join(tokens)
                print(merged)
                # Only return if longer than original (true fallback)
                if len(merged) > len(predicted_clean):

                    if field_type == "vin":
                        if re.match(r'^[A-HJ-NPR-Z0-9]{17}$', merged):
                            return merged

                    if field_type == "engine":
                        if re.match(r'^[A-Z0-9\-\/\.]{6,30}$', merged):
                            return merged

                # If not longer → keep original
                return predicted_value

    return predicted_value


def liberty_recover_value(pdf_text, predicted_value, field_type="engine"):
    """
    Search pages 10-13 for predicted_value.
    If found, check if it continues further in the same line.
    If a longer alphanumeric sequence exists, return expanded value.
    Otherwise return original.
    """

    if not predicted_value:
        return predicted_value

    pages = pdf_text.split("=== PAGE BREAK ===")

    # Pages 10-13 (1-based numbering)
    search_range = [1,2]  # zero-indexed

    predicted_clean = predicted_value.replace(" ", "").upper()

    for page_index in search_range:
        if page_index >= len(pages):
            continue

        page = pages[page_index].replace(",", " ")
        lines = page.splitlines()

        for line in lines:
            if predicted_clean in line.upper():

                # Extract continuous alphanumeric tokens
                tokens = re.findall(r'[A-Z0-9]+', line.upper())
                print(tokens)
                merged = "".join(tokens)
                print(merged)
                # Only return if longer than original (true fallback)
                if len(merged) > len(predicted_clean):

                    if field_type == "vin":
                        if re.match(r'^[A-HJ-NPR-Z0-9]{17}$', merged):
                            return merged

                    if field_type == "engine":
                        if re.match(r'^[A-Z0-9\-\/\.]{6,30}$', merged):
                            return merged

                # If not longer → keep original
                return predicted_value

    return predicted_value