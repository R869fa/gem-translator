# gem-translator

A command-line Python script for translating `.epub` books using the Gemini API without breaking the original layout.

Most automated translation tools strip out CSS, break drop caps, or scramble chapters. This script unpacks the EPUB, extracts only the text inside paragraph and heading tags (converting inline italics, bold text, and `<br/>` tags to Markdown), translates in chunks to keep narrative context, and rebuilds the archive with the original styles and table of contents intact.

## What it does

- **Keeps formatting intact:** Leaves stylesheets, custom fonts, drop cap classes, and chapter links untouched.
- **Key & model rotation:** Cycles through multiple API keys and moves models to the back of the queue if they hit rate limits (`429`) twice or network/server errors (`503`) four times.
- **Resumable progress:** Saves translated paragraphs to a `*_checkpoint.json` file after every batch, so you can stop and resume anytime without re-translating what's already done.
- **Paragraph fallback:** Tracks paragraphs with `[P_XXXXX]` markers. If a batch comes back misaligned, it automatically retries that chunk one paragraph at a time.
- **Custom prompts:** Pass your own target language, style rules, or glossary via `--prompt`. The files inside `prompts/` (`general_literary_ptbr.txt` and my personal prompt `warhammer_ptbr.txt`) are included as ready-to-use examples you can copy and adapt.

## Setup

1. Clone the repository and install the dependencies (using a virtual environment is optional, though recommended):

```powershell
git clone [https://github.com/R869fa/gem-translator.git](https://github.com/R869fa/gem-translator.git)
cd gem-translator
pip install -r requirements.txt
```

2. Get a free API key from [Google AI Studio](https://aistudio.google.com/apikey).

3. Copy `.env.example` to `.env` and paste your API key(s) (comma-separated) along with your preferred Gemini models:

```powershell
copy .env.example .env
```

## Usage

Translate a book using the default example prompt (`prompts/general_literary_ptbr.txt`):

```powershell
python main.py "path/to/book.epub"
```

Use a custom prompt/glossary (such as the included Warhammer 40k example) and set a custom output filename suffix:

```powershell
python main.py "path/to/book.epub" --prompt prompts/warhammer_ptbr.txt --suffix _PTBR
```

By default, the output file is saved in the same folder with `_translated.epub` appended to the original name.