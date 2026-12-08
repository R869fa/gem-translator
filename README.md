# Gem Translator

A literary **.epub** book translator powered by the Google Gemini API, engineered to preserve 100% of the original HTML/CSS structure (drop caps, italics, bold text, `<br/>` line breaks, custom fonts, and Table of Contents navigation) while maintaining narrative consistency.

## Features

- **DOM-Preserving Translation:** Extracts and reinjects only translatable text nodes without corrupting stylesheets, drop caps, internal `<br/>` breaks, or chapter anchors.
- **Dynamic Model Queue & Error Triage:** Rotates across multiple API keys and dynamically reorders models in real time—demoting models to the back of the queue after 2 quota errors (`429 RESOURCE_EXHAUSTED`) or 4 transient failures (`503 UNAVAILABLE` / network resets).
- **Automatic Checkpointing:** Saves translation progress paragraph-by-paragraph into a JSON file (`*_checkpoint.json`), allowing seamless pause and resume without wasting API quota.
- **Alignment Safeguard:** Validates exact `[P_XXXXX]` markers on every batch; if a block misaligns, it automatically falls back to paragraph-by-paragraph translation.
- **Customizable System Prompts:** Supports domain-specific glossaries and style guides via the `--prompt` CLI flag.

## Installation

1. Clone the repository and navigate into the directory:

   git clone https://github.com/R869fa/gem-translator.git
   cd gem-translator

2. Create and activate a virtual environment:

   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt

3. Configure your API keys:

   copy .env.example .env

   Open `.env` and add one or more Google AI Studio API keys separated by commas.

## Usage

**Default translation (general literary PT-BR):**

   python main.py "path/to/book.epub"

**Using a custom prompt/glossary (e.g., Warhammer 40k / Horus Heresy):**

   python main.py "path/to/book.epub" --prompt prompts/warhammer_ptbr.txt

The translated book will be generated in the same directory with the `_PTBR.epub` suffix.