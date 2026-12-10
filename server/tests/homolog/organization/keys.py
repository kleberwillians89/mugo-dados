"""Prints local-only JWT keys for the disposable stack (shell assignments)."""
import sys, time
import jwt
secret = sys.argv[1]
now = int(time.time())
for name, role in (("ANON_KEY", "anon"), ("SERVICE_KEY", "service_role")):
    print(f"{name}={jwt.encode({'role': role, 'iss': 'homolog', 'iat': now, 'exp': now + 86400}, secret, algorithm='HS256')}")
