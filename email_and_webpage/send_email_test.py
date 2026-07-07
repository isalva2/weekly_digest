import os
import sys
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import markdown

# --------------------------------------------------
# Configuration
# --------------------------------------------------
# Edit these values directly in the code as needed.
config = {
    "markdown_file": "markdown_test.md",
    "subject": "Markdown Formatted Status Report",
    "from_address": "masonj@anl.gov",
    "smtp_server": "smtp.office365.com",
    "smtp_port": 587,
    "smtp_username": "masonj@anl.gov",
    # For better security, you can leave this as None and use the SMTP_PASSWORD
    # environment variable instead.
    "smtp_password": None,
}

# --------------------------------------------------
# Recipient list
# --------------------------------------------------
# Edit this list directly to change the recipients.
recipients = [
    "masonj@anl.gov",
]

# --------------------------------------------------
# Resolve SMTP password
# --------------------------------------------------
# Prefer the value in config; if absent, fall back to environment variable.
smtp_password = config["smtp_password"] or os.getenv("SMTP_PASSWORD")

if not smtp_password:
    print("Error: SMTP password not provided.")
    print("Set config['smtp_password'] or define the SMTP_PASSWORD environment variable.")
    sys.exit(1)

# --------------------------------------------------
# Validate recipient list
# --------------------------------------------------
if not recipients:
    print("Error: Recipient list is empty.")
    sys.exit(1)

# --------------------------------------------------
# Validate markdown file exists
# --------------------------------------------------
script_dir = os.path.dirname(os.path.abspath(__file__))
markdown_file = os.path.join(script_dir, config["markdown_file"])

if not os.path.exists(markdown_file):
    print(f"Error: Markdown file not found: {markdown_file}")
    sys.exit(1)

# --------------------------------------------------
# Read markdown content
# --------------------------------------------------
with open(markdown_file, "r", encoding="utf-8") as f:
    markdown_text = f.read()

# --------------------------------------------------
# Convert markdown to HTML
# --------------------------------------------------
# Convert markdown syntax into HTML.
html_fragment = markdown.markdown(markdown_text)

# Wrap the HTML fragment in a simple, email-friendly HTML document.
styled_html_body = f"""
<html>
<head>
<style>
body {{
    font-family: Segoe UI, Arial, sans-serif;
    color: #333333;
    line-height: 1.6;
    margin: 20px;
}}
h1, h2, h3 {{
    color: #0078d4;
    margin-top: 24px;
}}
p {{
    margin: 0 0 12px 0;
}}
ul, ol {{
    padding-left: 24px;
    margin-bottom: 12px;
}}
code {{
    background-color: #f4f4f4;
    padding: 2px 4px;
    border-radius: 4px;
    font-family: Consolas, monospace;
}}
pre {{
    background-color: #f4f4f4;
    padding: 12px;
    border-radius: 6px;
    overflow-x: auto;
}}
</style>
</head>
<body>
{html_fragment}
</body>
</html>
"""

# --------------------------------------------------
# Build MIME email
# --------------------------------------------------
# Create an email with both plain-text and HTML bodies.
message = MIMEMultipart("alternative")
message["Subject"] = config["subject"]
message["From"] = config["from_address"]
message["To"] = ", ".join(recipients)

# Plain-text fallback uses the original markdown content.
plain_part = MIMEText(markdown_text, "plain", "utf-8")

# HTML part uses the converted and styled HTML.
html_part = MIMEText(styled_html_body, "html", "utf-8")

message.attach(plain_part)
message.attach(html_part)

# --------------------------------------------------
# Send email via SMTP
# --------------------------------------------------
try:
    # Establish a connection to the SMTP server
    with smtplib.SMTP(config["smtp_server"], config["smtp_port"]) as server:
        # Identify the client to the SMTP server
        server.ehlo()

        # Upgrade the connection to TLS for secure authentication
        server.starttls()
        server.ehlo()

        # Authenticate using the configured SMTP credentials
        server.login(config["smtp_username"], smtp_password)

        # Send the email
        server.sendmail(config["from_address"], recipients, message.as_string())

    print("Email sent successfully.")

except Exception as e:
    print("Error sending email:")
    print(str(e))
    sys.exit(1)