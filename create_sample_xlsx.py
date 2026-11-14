"""Creates a sample companies.xlsx so you can test the agent quickly."""

from openpyxl import Workbook

wb = Workbook()
ws = wb.active
ws.title = "Companies"
ws.append(["Company Name", "Email"])
ws.append(["Acme Corp", "info@acme.com"])
ws.append(["Globex Ltd", "contact@globex.com"])
ws.append(["Initech", "hello@initech.io"])
ws.append(["Umbrella Health", "office@umbrellahealth.com"])

wb.save("companies.xlsx")
print("Created companies.xlsx with 4 sample companies.")
