"""Run production PDF OCR locally without sending or storing the document."""
import argparse
import sys
import time
from pathlib import Path

from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.whatsapp import media_worker


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pdf", type=Path)
    args = parser.parse_args()
    try:
        import psutil
        process = psutil.Process()
    except ImportError:
        process = None
    with args.pdf.open("rb") as stream:
        reader = PdfReader(stream, strict=True)
        total = passed = 0
        for index, page in enumerate(reader.pages, 1):
            start = time.perf_counter()
            result = media_worker._ocr_page(page)
            elapsed = time.perf_counter() - start
            text = result.pop("text")
            if text:
                total += len(text) + bool(total)
            passed += result["passed"]
            if process:
                info = process.memory_info()
                result["peak_MiB" if hasattr(info, "peak_wset") else "rss_MiB"] = round(
                    getattr(info, "peak_wset", info.rss) / 2**20, 1)
            print(index, result, "seconds", round(elapsed, 2), flush=True)
        print("characters", total, "passed", passed, "/", len(reader.pages))


if __name__ == "__main__":
    main()
