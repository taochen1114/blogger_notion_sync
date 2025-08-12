from google.auth import default
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/blogger.readonly"]

def main():
    creds, _ = default(scopes=SCOPES)
    svc = build("blogger", "v3", credentials=creds)
    resp = svc.blogs().listByUser(userId="self").execute()
    for b in resp.get("items", []):
        print(f"{b['name']}  (blogId={b['id']})")

if __name__ == "__main__":
    main()


