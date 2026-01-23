import base64
import boto3
import json
from botocore.exceptions import ClientError


def authenticate_user(auth_header: str):
    """
    Validates Basic Auth credentials (username:password) against AWS Cognito.
    Returns a tuple: (success: bool, message: str)
    """
    if not auth_header or not auth_header.startswith("Basic "):
        return False, "Invalid or missing Authorization header"

    try:
        encoded_str = auth_header[len("Basic "):]
        decoded_bytes = base64.b64decode(encoded_str)
        decoded_str = decoded_bytes.decode('utf-8')
        username, password = decoded_str.split(':', 1)
    except Exception:
        return False, "Malformed Authorization header"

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

        # Handle password change challenge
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

        return True, "Authentication successful"

    except ClientError as e:
        return False, f"Unauthorized: {str(e)}"
