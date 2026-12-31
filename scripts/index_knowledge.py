"""Run once before starting workers, or after editing the corpus or encoder."""

from app.config import load_settings
from app.rag.pdf_source import pdf_index
from app.rag.vector import client


def main():
    load_settings()
    with client() as db:
        index = pdf_index(db, build=True)
        index.build()
        print(f"Ready: {index.name} ({len(index.rows)} PDF passages)")
        if index.search:
            print(f"Search: {index.search.name} ({len(index.search.rows)} phrases)")


if __name__ == "__main__":
    main()
