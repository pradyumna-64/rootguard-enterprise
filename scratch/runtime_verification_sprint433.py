import json
import urllib.request
import urllib.error

def run_verification():
    base_url = "http://localhost:8000"
    
    # 1. Login to get access token
    login_url = f"{base_url}/api/v1/auth/login"
    login_data = "username=admin%40rootguard.io&password=AdminPassword123%21"
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    
    req = urllib.request.Request(login_url, data=login_data.encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            token = data["access_token"]
            print(f"[+] Login successful. Token acquired.")
    except Exception as e:
        print(f"[-] Login failed: {e}")
        return

    # 2. Get Services
    services_url = f"{base_url}/api/v1/projects/services"
    auth_headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    req = urllib.request.Request(services_url, headers=auth_headers, method="GET")
    service_id = None
    try:
        with urllib.request.urlopen(req) as resp:
            services = json.loads(resp.read().decode("utf-8"))
            if services:
                service_id = services[0]["id"]
                print(f"[+] Found Service ID: {service_id}")
    except Exception as e:
        print(f"[-] Service fetch failed: {e}")
        return

    if not service_id:
        print("[-] No service found.")
        return

    # 3. Call POST /api/v1/incidents/summary/verify
    verify_url = f"{base_url}/api/v1/incidents/summary/verify"
    payload = json.dumps({
        "service_id": service_id,
        "latency_ms": 650.0,
        "status_code": 500,
        "is_error": True,
        "reset_window": True
    }).encode("utf-8")
    
    req = urllib.request.Request(verify_url, data=payload, headers=auth_headers, method="POST")
    try:
        with urllib.request.urlopen(req) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            print("\n[+] Verification Endpoint Result:")
            print(json.dumps(result, indent=2))
    except urllib.error.HTTPError as e:
        print(f"[-] Verification endpoint HTTP error {e.code}: {e.read().decode('utf-8')}")
    except Exception as e:
        print(f"[-] Verification endpoint failed: {e}")

if __name__ == "__main__":
    run_verification()
