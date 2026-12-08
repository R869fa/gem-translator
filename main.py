import os
import re
import sys
import json
import time
import argparse
import warnings
import zipfile
import tempfile
from pathlib import Path
from bs4 import BeautifulSoup, NavigableString, XMLParsedAsHTMLWarning
from dotenv import load_dotenv
from google import genai
from google.genai import types
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
load_dotenv()
console = Console()

TARGET_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "li"}


class GeminiKeyRotator:
    """Manages API key rotation and a dynamic model priority queue with error triage (429 vs 503)."""

    def __init__(self, keys: list[str], models: list[str], system_instruction: str):
        clean_keys = [k.strip() for k in keys if k.strip()]
        if not clean_keys:
            raise ValueError("No API keys found in GEMINI_API_KEYS inside the .env file.")

        clean_models = [m.strip() for m in models if m.strip()]
        if not clean_models:
            raise ValueError("No models found in GEMINI_MODELS inside the .env file.")

        self.clients = [genai.Client(api_key=k) for k in clean_keys]
        self.models = clean_models
        self.system_instruction = system_instruction
        self.current_key_idx = 0
        self.quota_errors = 0
        self.transient_errors = 0

    @property
    def active_model(self) -> str:
        return self.models[0]

    def _demote_current_model(self, reason: str):
        if len(self.models) > 1:
            failed_model = self.models.pop(0)
            self.models.append(failed_model)
            console.print(
                f"[bold magenta]{reason} Moving {failed_model} to the back of the queue -> "
                f"Next: {self.active_model}[/bold magenta]"
            )
        self.quota_errors = 0
        self.transient_errors = 0

    def translate_chunk(self, text: str, max_retries: int = 210) -> str:
        total_keys = len(self.clients)
        for attempt in range(max_retries):
            client = self.clients[self.current_key_idx]
            key_label = f"API #{self.current_key_idx + 1}"
            model_name = self.active_model

            self.current_key_idx = (self.current_key_idx + 1) % total_keys

            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=text,
                    config=types.GenerateContentConfig(
                        system_instruction=self.system_instruction,
                        temperature=0.2,
                    ),
                )
                if response.text:
                    self.quota_errors = 0
                    self.transient_errors = 0
                    return response.text.strip()
            except Exception as e:
                err_msg = str(e)
                is_quota = "429" in err_msg or "RESOURCE_EXHAUSTED" in err_msg

                if is_quota:
                    self.quota_errors += 1
                    limit_label = f"quota {self.quota_errors}/2"
                else:
                    self.transient_errors += 1
                    limit_label = f"transient {self.transient_errors}/4"

                wait_time = min(3 * ((attempt % 4) + 1), 12)
                console.print(
                    f"[yellow]Warning ({key_label} | {model_name} | {limit_label}): "
                    f"{err_msg[:75]}... ({wait_time}s)[/yellow]"
                )

                if self.quota_errors >= 2:
                    self._demote_current_model("Quota limit (429) hit 2x!")
                elif self.transient_errors >= 4:
                    self._demote_current_model("Transient error (503/Network) hit 4x!")

                time.sleep(wait_time)

        raise RuntimeError("All API keys and models failed after multiple retries.")


def html_inline_to_md(tag) -> tuple[str, str | None]:
    """Converts inline HTML tags to Markdown while preserving <br/> breaks and drop caps."""
    dropcap_class = None
    first_child = next((c for c in tag.contents if not (isinstance(c, NavigableString) and not c.strip())), None)

    if first_child and getattr(first_child, "name", None) == "span":
        span_text = first_child.get_text()
        if len(span_text.strip()) == 1 and first_child.get("class"):
            dropcap_class = " ".join(first_child.get("class"))
            first_child.replace_with(span_text)

    clone = BeautifulSoup(str(tag), "lxml").find(tag.name)

    for em in clone.find_all(["i", "em"]):
        em.replace_with(f"*{em.get_text()}*")
    for strong in clone.find_all(["b", "strong"]):
        strong.replace_with(f"**{strong.get_text()}**")
    for br in clone.find_all("br"):
        br.replace_with("\n")

    text = clone.get_text()
    text = "\n".join(re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in text.splitlines() if line.strip())
    return text, dropcap_class


def md_to_html_fragment(md_text: str, dropcap_class: str | None = None) -> BeautifulSoup:
    """Converts Markdown and line breaks back to HTML and restores drop cap spans."""
    html_str = (
        md_text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    html_str = re.sub(r"\*\*([^\s*](?:[^*]*[^\s*])?)\*\*", r"<b>\1</b>", html_str)
    html_str = re.sub(r"\*([^\s*](?:[^*]*[^\s*])?)\*", r"<i>\1</i>", html_str)
    html_str = html_str.replace("\n", "<br/>")

    if dropcap_class and html_str:
        html_str = re.sub(
            r"^(\s*(?:<[^>]+>)*)([\w\"'\u201c\u201d\u2014])",
            rf'\1<span class="{dropcap_class}">\2</span>',
            html_str,
            count=1,
        )

    return BeautifulSoup(html_str, "lxml").body


def chunk_paragraphs(items: list[dict], max_words: int = 1400) -> list[list[dict]]:
    """Groups paragraphs into ~1400-word chunks to preserve literary context."""
    chunks, current_chunk, word_count = [], [], 0
    for item in items:
        words = len(item["text"].split())
        if current_chunk and (word_count + words > max_words):
            chunks.append(current_chunk)
            current_chunk, word_count = [], 0
        current_chunk.append(item)
        word_count += words
    if current_chunk:
        chunks.append(current_chunk)
    return chunks


def parse_translated_chunk(raw_response: str, expected_ids: list[str]) -> dict[str, str]:
    """Extracts each translated paragraph while validating exact [P_00000] markers."""
    pattern = re.compile(r"\[(P_\d+)\]\s*(.*?)(?=\n*\[P_\d+\]|\Z)", re.DOTALL)
    matches = dict(pattern.findall(raw_response))

    if set(matches.keys()) != set(expected_ids):
        raise ValueError(f"Expected {len(expected_ids)} aligned paragraphs, but received {len(matches)}.")
    return {pid: matches[pid].strip() for pid in expected_ids}


def pack_epub(source_dir: Path, output_epub: Path):
    """Repackages the extracted folder into a valid .epub archive (uncompressed mimetype)."""
    with zipfile.ZipFile(output_epub, "w") as zf:
        mimetype_file = source_dir / "mimetype"
        if mimetype_file.exists():
            zf.write(mimetype_file, "mimetype", compress_type=zipfile.ZIP_STORED)

        for root, _, files in os.walk(source_dir):
            for file in files:
                full_path = Path(root) / file
                rel_path = full_path.relative_to(source_dir).as_posix()
                if rel_path == "mimetype":
                    continue
                zf.write(full_path, rel_path, compress_type=zipfile.ZIP_DEFLATED)


def translate_epub(epub_path: Path, prompt_file: Path):
    if not epub_path.exists():
        console.print(f"[red]File not found: {epub_path}[/red]")
        sys.exit(1)

    if not prompt_file.exists():
        console.print(f"[red]Prompt file not found: {prompt_file}[/red]")
        sys.exit(1)

    keys = os.getenv("GEMINI_API_KEYS", "").split(",")
    raw_models = os.getenv("GEMINI_MODELS") or os.getenv("GEMINI_MODEL", "gemini-3.6-flash")
    models = raw_models.split(",")

    base_prompt = prompt_file.read_text(encoding="utf-8")
    format_guard = (
        "\n\nCRITICAL PARAGRAPH ALIGNMENT RULE:\n"
        "Each paragraph starts with a marker like [P_00001]. Keep every [P_XXXXX] marker intact at the start "
        "of its corresponding translated paragraph. Never merge or split markers. Preserve internal line breaks. "
        "Use ONLY *italics* and **bold** for emphasis—never output raw HTML tags."
    )

    rotator = GeminiKeyRotator(keys, models, base_prompt + format_guard)
    checkpoint_path = epub_path.with_name(f"{epub_path.stem}_checkpoint.json")
    output_epub = epub_path.with_name(f"{epub_path.stem}_PTBR.epub")

    checkpoint: dict[str, str] = {}
    if checkpoint_path.exists():
        checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        console.print(f"[cyan]Checkpoint loaded: {len(checkpoint)} paragraphs already translated.[/cyan]")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        with zipfile.ZipFile(epub_path, "r") as zf:
            zf.extractall(tmp_path)

        xhtml_files = sorted(list(tmp_path.rglob("*.xhtml")) + list(tmp_path.rglob("*.html")))
        all_paragraphs = []
        soups = {}

        global_idx = 0
        for file_path in xhtml_files:
            soup = BeautifulSoup(file_path.read_bytes(), "lxml")
            soups[file_path] = soup

            for tag in soup.find_all(TARGET_TAGS):
                if tag.find(TARGET_TAGS):
                    continue
                md_text, dropcap_class = html_inline_to_md(tag)
                if not md_text or md_text in {"* * *", "***", "---"}:
                    continue

                pid = f"P_{global_idx:05d}"
                global_idx += 1
                all_paragraphs.append({
                    "id": pid,
                    "tag": tag,
                    "text": md_text,
                    "dropcap": dropcap_class,
                })

        pending = [p for p in all_paragraphs if p["id"] not in checkpoint]
        chunks = chunk_paragraphs(pending, max_words=1400)

        console.print(
            f"[bold green]Models: {', '.join(rotator.models)} | Prompt: {prompt_file.name} | "
            f"Total: {len(all_paragraphs)} paragraphs | Pending: {len(pending)} ({len(chunks)} chunks)[/bold green]"
        )

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Translating book...", total=len(chunks))

            for chunk in chunks:
                payload = "\n\n".join(f"[{p['id']}] {p['text']}" for p in chunk)
                expected_ids = [p["id"] for p in chunk]

                try:
                    raw_out = rotator.translate_chunk(payload)
                    translated_map = parse_translated_chunk(raw_out, expected_ids)
                except ValueError:
                    console.print("[yellow]Chunk misalignment detected, retrying paragraph-by-paragraph...[/yellow]")
                    translated_map = {}
                    for p in chunk:
                        single_out = rotator.translate_chunk(f"[{p['id']}] {p['text']}")
                        translated_map[p["id"]] = re.sub(r"^\[P_\d+\]\s*", "", single_out).strip()

                checkpoint.update(translated_map)
                checkpoint_path.write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2), encoding="utf-8")
                progress.advance(task)

        for p in all_paragraphs:
            translated_md = checkpoint.get(p["id"], p["text"])
            fragment = md_to_html_fragment(translated_md, p["dropcap"])
            p["tag"].clear()
            if fragment:
                for child in list(fragment.contents):
                    p["tag"].append(child)

        for file_path, soup in soups.items():
            file_path.write_bytes(soup.encode("utf-8"))

        pack_epub(tmp_path, output_epub)
        console.print(f"[bold cyan]Done! Output saved to: {output_epub}[/bold cyan]")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Translate EPUB books while preserving HTML/CSS structure via Gemini API.")
    parser.add_argument("epub", type=Path, help="Path to the source .epub file")
    parser.add_argument(
        "--prompt",
        type=Path,
        default=Path("prompts/general_literary_ptbr.txt"),
        help="Path to the system prompt file (default: prompts/general_literary_ptbr.txt)",
    )
    args = parser.parse_args()
    translate_epub(args.epub, args.prompt)