# gem-translator

A command-line Python script for translating `.epub` books using the Gemini API without breaking the original layout.

Most automated translation tools strip out CSS, break drop caps, or scramble chapters. This script unpacks the EPUB, extracts only the text inside paragraph and heading tags (converting inline italics, bold text, and `<br/>` tags to Markdown), translates in chunks to keep narrative context, and rebuilds the archive with the original styles and table of contents intact.

## What it does

- **Keeps formatting intact:** Leaves stylesheets, custom fonts, drop cap classes, and chapter links untouched.
- **Key & model rotation:** Cycles through multiple API keys and moves models to the back of the queue if they hit rate limits (`429`) twice or network/server errors (`503`) four times.
- **Resumable progress:** Saves translated paragraphs to a `*_checkpoint.json` file after every batch, so you can stop and resume anytime without re-translating what's already done.
- **Paragraph fallback:** Tracks paragraphs with `[P_XXXXX]` markers. If a batch comes back misaligned, it automatically retries that chunk one paragraph at a time.
- **Custom prompts:** Pass your own glossary or style instructions via `--prompt` (includes a general literary PT-BR prompt and a Warhammer 40k glossary).

## Setup

1. Clone the repo and enter the folder:

```powershell
git clone [https://github.com/R869fa/gem-translator.git](https://github.com/R869fa/gem-translator.git)
cd gem-translator
```

2. Create a virtual environment and install the dependencies:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

3. Copy `.env.example` to `.env` and add your Google AI Studio API keys (comma-separated) and model list:

```powershell
copy .env.example .env
```

## Usage

Translate a book using the default prompt (`prompts/general_literary_ptbr.txt`):

```powershell
python main.py "path/to/book.epub"
```

Use a custom prompt and output filename suffix:

```powershell
python main.py "path/to/book.epub" --prompt prompts/warhammer_ptbr.txt --suffix _PTBR
```

By default, the output file is saved in the same folder with `_translated.epub` appended to the original name.