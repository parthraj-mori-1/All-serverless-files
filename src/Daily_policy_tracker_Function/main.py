import json
import boto3
import pandas as pd
from io import BytesIO
from datetime import datetime

s3 = boto3.client("s3")
BUCKET = "landmark-policy-data"

def read_excel_all_sheets_flat(key):
    obj = s3.get_object(Bucket=BUCKET, Key=key)
    sheets = pd.read_excel(BytesIO(obj["Body"].read()), sheet_name=None)

    # Merge all sheets into one dataframe
    combined_df = pd.concat(sheets.values(), ignore_index=True)

    return combined_df
def lambda_handler(event, context):
    vehicle_df = read_excel_all_sheets_flat("tracking/vehicle_processing_records.xlsx")
    health_df = read_excel_all_sheets_flat("tracking/health_processing_records.xlsx")

    vehicle_df = vehicle_df.where(pd.notnull(vehicle_df), None)
    health_df = health_df.where(pd.notnull(health_df), None)

    output = {
        "vehicle": vehicle_df.to_dict(orient="records"),
        "health": health_df.to_dict(orient="records"),
        "generated_on": datetime.utcnow().isoformat()
    }

    s3.put_object(
        Bucket=BUCKET,
        Key="tracking/dashboard_data.json",
        Body=json.dumps(output, default=str),
        ContentType="application/json"
    )

    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Headers': '*',
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Methods': '*'
        },
        "body": "Dashboard data generated successfully"
    }