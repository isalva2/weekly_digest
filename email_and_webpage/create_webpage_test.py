# This script reads a Markdown file, converts it into HTML,
# wraps it in a styled web page template, and writes the result
# to an output HTML file. The code is organized into functions
# so it is easier to update and maintain in the future.

import os
import sys
import markdown
from datetime import datetime


def get_script_directory():
    # Return the directory where this script is located
    return os.path.dirname(os.path.abspath(__file__))


def build_file_path(base_dir, file_name):
    # Join a base directory and file name into a full file path
    return os.path.join(base_dir, file_name)


def validate_file_exists(file_path):
    # Check whether the given file exists
    if not os.path.exists(file_path):
        print(f"Error: File not found: {file_path}")
        sys.exit(1)


def read_markdown_file(file_path):
    # Open and read the Markdown file contents
    with open(file_path, "r", encoding="utf-8") as md_file:
        return md_file.read()


def convert_markdown_to_html(md_text, extensions=None):
    # Convert Markdown text into HTML using optional extensions
    if extensions is None:
        extensions = ["extra", "tables", "fenced_code"]
    return markdown.markdown(md_text, extensions=extensions)


def generate_html_page(page_title, header_title, header_subtitle, html_content, generated_timestamp):
    # Build and return a complete styled HTML page as a string
    return f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{page_title}</title>
    <style>
        body {{
            margin: 0;
            font-family: Arial, sans-serif;
            background: #f4f6f8;
            color: #222;
        }}
        header {{
            background: #1f4e79;
            color: white;
            padding: 30px 20px;
            text-align: center;
        }}
        main {{
            max-width: 900px;
            margin: 30px auto;
            background: white;
            padding: 40px;
            border-radius: 10px;
            box-shadow: 0 4px 12px rgba(0,0,0,0.08);
        }}
        footer {{
            text-align: center;
            color: #666;
            padding: 20px;
            font-size: 0.9em;
        }}
        h1, h2, h3 {{
            color: #1f4e79;
        }}
        pre {{
            background: #f0f0f0;
            padding: 15px;
            overflow-x: auto;
            border-radius: 5px;
        }}
        code {{
            font-family: monospace;
        }}
        table {{
            width: 100%;
            border-collapse: collapse;
            margin-top: 20px;
        }}
        th, td {{
            border: 1px solid #ccc;
            padding: 10px;
        }}
        th {{
            background: #e9eef3;
        }}
    </style>
</head>
<body>
    <header>
        <h1>{header_title}</h1>
        <p>{header_subtitle}</p>
    </header>
    <main>
        {html_content}
    </main>
    <footer>
        Generated on {generated_timestamp}
    </footer>
</body>
</html>
"""


def write_html_file(output_path, html_page):
    # Write the generated HTML page to the output file
    with open(output_path, "w", encoding="utf-8") as output_file:
        output_file.write(html_page)


def build_webpage_from_markdown(config):
    # Main workflow function that handles the full Markdown-to-HTML process

    script_dir = get_script_directory()

    markdown_file = build_file_path(script_dir, config["markdown_file"])
    output_file = build_file_path(script_dir, config["output_html_file"])

    validate_file_exists(markdown_file)

    md_text = read_markdown_file(markdown_file)

    html_content = convert_markdown_to_html(
        md_text,
        extensions=config.get("markdown_extensions", ["extra", "tables", "fenced_code"])
    )

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    html_page = generate_html_page(
        page_title=config.get("page_title", "Summary"),
        header_title=config.get("header_title", "Summary"),
        header_subtitle=config.get("header_subtitle", "Generated from Markdown"),
        html_content=html_content,
        generated_timestamp=timestamp
    )

    write_html_file(output_file, html_page)

    print(f"Created HTML webpage: {output_file}")


def main():
    # Configuration values for the webpage generation process
    config = {
        "markdown_file": "markdown_test.md",
        "output_html_file": "summary.html",
        "page_title": "Summary",
        "header_title": "Summary",
        "header_subtitle": "Generated from Markdown",
        "markdown_extensions": ["extra", "tables", "fenced_code"]
    }

    build_webpage_from_markdown(config)


if __name__ == "__main__":
    main()