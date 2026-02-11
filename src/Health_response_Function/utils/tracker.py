import boto3
import pandas as pd
from datetime import datetime
from io import BytesIO
import json

s3_client = boto3.client("s3")

def log_processing_to_excel(bucket_name, file_key, processing_record):
    """
    ULTRA-FAST tracking with DEBUG logging
    """
    try:
        print(f"[TRACKING] Starting log_processing_to_excel")
        
        # Read existing file
        all_sheets = {}
        try:
            existing_file = s3_client.get_object(Bucket=bucket_name, Key=file_key)
            all_sheets = pd.read_excel(BytesIO(existing_file['Body'].read()), sheet_name=None)
        except s3_client.exceptions.NoSuchKey:
            all_sheets = {}
        except Exception as e:
            #print(f"[TRACKING] ❌ Error reading file: {str(e)}")
            all_sheets = {}
        
        # Get month sheet name
        date_str = processing_record['date']
        dt = datetime.fromisoformat(date_str)
        month_name = dt.strftime("%B %Y")
        new_record = pd.DataFrame([{
            'Date': dt.strftime("%d-%b-%Y"),
            'Start Time': dt.strftime("%H:%M:%S"),
            'End Time': processing_record['end_time'].strftime("%H:%M:%S"),
            'Policy Number': processing_record['policy_number'],
            'Company': processing_record['company'],
            'LLM Input Tokens': processing_record['input_tokens'],
            'LLM Output Tokens': processing_record['output_tokens']
        }])
        
        print(f"[TRACKING] New record created")
        
        # Append to existing sheet or create new
        if month_name in all_sheets:
            all_sheets[month_name] = pd.concat([all_sheets[month_name], new_record], ignore_index=True)
        else:
            all_sheets[month_name] = new_record
           
        
        # Write back to S3
        print(f"[TRACKING] Preparing to write {len(all_sheets)} sheet(s) to S3...")
        buffer = BytesIO()
        with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
            for sheet_name, df in all_sheets.items():
                df.to_excel(writer, sheet_name=sheet_name, index=False)
        
        buffer.seek(0)
        file_size = len(buffer.getvalue())

        s3_client.put_object(
            Bucket=bucket_name,
            Key=file_key,
            Body=buffer.getvalue(),
            ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        
        print(f"[TRACKING] ✅ Successfully uploaded to S3")
        return True, "Logged successfully"
        
    except Exception as e:
        print(f"[TRACKING] ❌ ERROR: {str(e)}")
        import traceback
        traceback.print_exc()
        return False, str(e)