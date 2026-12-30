"""Run once before starting scale workers, or after editing the corpus or encoder."""

from dotenv import load_dotenv

from app.pdf_source import pdf_index
from app.vector import client


def main():
    load_dotenv()
    with client() as db:
        index = pdf_index(db, build=True)
        index.build()
        print(f"Ready: {index.name} ({len(index.rows)} PDF passages)")


if __name__ == "__main__":
    main()
