import base64
import boto3
import fitz
import json
import re
import pytz
from datetime import datetime
from utils.auth_utils import *
from utils.text_utils import *
from utils.pdfextractor import *


# Initialize AWS clients
s3_client = boto3.client("s3")
# bedrock = boto3.client(service_name='bedrock', region_name='ap-south-1')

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

    if 'body' not in event:
        return {
            'statusCode': 400,
            'body': json.dumps({'error': 'Missing PDF content'})
        }
    file_content = base64.b64decode(event['body'])
    
    # Hybrid PDF text extraction approach for maximum accuracy across various PDF formats 

    pdf_document = fitz.open(stream=file_content, filetype="pdf")
    page_texts = []
    
    for page in pdf_document:
        
        # Get text with layout preserved
        text = page.get_text("text", sort=True)  # sort=True helps with reading order
        
        # Alternative: Use "dict" mode for more structure
        # blocks = page.get_text("dict")["blocks"]
        # This gives you x,y coordinates and you can reconstruct layout
        
        page_texts.append(text)
    
        pdf_text="\n\n=== PAGE BREAK ===\n\n".join(page_texts)
    
    company, pages_required = detect_company_from_text(pdf_text, df_tf_page)

    # Step 2: Fallback to header-based detection
    if not company:
        company, pages_required = detect_company_name(pdf_document, df_tf_page)

    print("Detected company:", company)
    print("policy pages:", pages_required)
    businesscity = get_city_context(pdf_text,company)
    print(businesscity)
    # valid_pages = get_valid_pages(pages_required, pdf_document)
    # required_text = extract_text_without_footer(pdf_document, valid_pages)

    # # Normalize text
    # required_text = normalize_pdf_text(required_text)


    required_text = extract_pdf_robust(file_content,pages_required)

    # required_text = clean_extracted_text(
    #     extracted,
    #     normalize=False,              # Fix "P o l i c y" -> "Policy"
    #     remove_headers=True,         # Remove repeating headers/footers 
    #     min_occurrences=2            # Line must repeat 2+ times to be removed
    # )
        # -------- Store extracted text to S3 --------
    # Add company and business city metadata at the top
    time=datetime.now(ist)
    metadata_header = f"""
    starttime: {time}
    ================
    DOCUMENT METADATA
    ================
    Company: {company}
    BusinessAddress: {businesscity}
    ================

    """

    required_text = metadata_header + required_text
    BUCKET_NAME = "landmark-policy-data"   # already allowed in IAM

    s3_key = f"health_extracted_text.txt"

    s3_client.put_object(
        Bucket=BUCKET_NAME,
        Key=s3_key,
        Body=required_text.encode("utf-8"),
        ContentType="text/plain"
    )

    print(f"Extracted text stored at s3://{BUCKET_NAME}/{s3_key}")

    response={
        'Status':'PDF Text extracted Successfully'
    }
    print("***********Process Completed**********")
                    
    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Headers': '*',
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Methods': '*'
        },
        'body': json.dumps(response)
    }
