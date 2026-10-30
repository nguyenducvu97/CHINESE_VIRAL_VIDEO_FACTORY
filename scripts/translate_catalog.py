import sys
from src.discovery.db import VideoCatalogDB
from src.subtitle.adapters.drama_translator import DramaTranslationAdapter

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

def main():
    db = VideoCatalogDB()
    history = db.list_download_history()
    print(f"Total history items: {len(history)}")

    translator = DramaTranslationAdapter()
    for h in history:
        zh = h.get("original_title")
        if not zh:
            continue
        vi = translator.translate_text(zh)
        print(f"[+] {zh} --> {vi}")
        db.update_translated_title(h["dedup_key"], vi)

    print("Successfully translated and saved all video titles in SQLite!")

if __name__ == "__main__":
    main()

