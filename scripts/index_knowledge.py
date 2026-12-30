"""Run once before starting scale workers, or after editing the corpus or encoder."""

from dotenv import load_dotenv

from app.brain import DOCS
from app.vector import VectorIndex, client


def main():
    load_dotenv()
    with client() as db:
        index = VectorIndex(db, DOCS)
        index.build()
        print(f"Ready: {index.name} ({len(index.rows)} vectors, {len(DOCS)} entries)")


if __name__ == "__main__":
    main()
