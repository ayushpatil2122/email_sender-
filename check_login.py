"""Standalone SMTP login test — type credentials once, see the exact result.

Run:  python check_login.py
(Safe to delete afterwards.)
"""

from smtp_sender import test_login

print("=== Titan SMTP login test ===")
email = input("Email address: ").strip()
password = input("Password (visible so you can check it): ").strip()

print(f"\nTrying {email} on smtp.titan.email:465 ...\n")
ok, message = test_login("smtp.titan.email", 465, email, password)

print("RESULT:", "SUCCESS - login works!" if ok else "FAILED")
print("-" * 60)
print(message)

if ok:
    # Save the working credentials into .env so the app picks them up
    try:
        with open(".env", "r", encoding="utf-8") as f:
            lines = f.readlines()
        out, seen = [], set()
        for line in lines:
            key = line.split("=", 1)[0].strip()
            if key == "EMAIL_ADDRESS":
                out.append(f"EMAIL_ADDRESS={email}\n")
                seen.add("EMAIL_ADDRESS")
            elif key == "EMAIL_PASSWORD":
                out.append(f"EMAIL_PASSWORD={password}\n")
                seen.add("EMAIL_PASSWORD")
            else:
                out.append(line)
        if "EMAIL_ADDRESS" not in seen:
            out.append(f"EMAIL_ADDRESS={email}\n")
        if "EMAIL_PASSWORD" not in seen:
            out.append(f"EMAIL_PASSWORD={password}\n")
        with open(".env", "w", encoding="utf-8") as f:
            f.writelines(out)
        print("\nSaved to .env - restart the app and it will use these automatically.")
    except OSError as exc:
        print(f"\nCould not save .env: {exc}")
