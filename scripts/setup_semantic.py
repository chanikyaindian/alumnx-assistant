"""Explicit preparation step for a fresh installation. No API credentials needed."""

from pathlib import Path

from app.semantic import FILES, MODEL, REVISION, model_path


def prepare():
    directory = model_path()
    if not all((directory / f).is_file() for f in FILES):
        from huggingface_hub import snapshot_download

        directory = Path(
            snapshot_download(
                repo_id=MODEL,
                revision=REVISION,
                allow_patterns=list(FILES),
                token=False,
            )
        )
        if directory.resolve() != model_path().resolve():
            raise RuntimeError(
                "Set MINILM_PATH to the downloaded snapshot or unset it to use the default cache."
            )
    from app import brain, rerank

    if rerank.load() is None:
        from huggingface_hub import snapshot_download

        snapshot_download(
            repo_id=rerank.MODEL,
            revision=rerank.REVISION,
            allow_patterns=list(rerank.FILES),
            token=False,
        )
        rerank.load.cache_clear()
        if rerank.load() is None:
            raise RuntimeError("Offline reranker files unavailable.")

    matches = brain.EVIDENCE.semantic.scores("What are the teaching hours?")
    if len(matches) != len(brain.DOCS):
        raise RuntimeError("Check model files, dependencies and SEMANTIC_SEARCH.")
    print("Local MiniLM ready for", len(matches), "knowledge entries.")


if __name__ == "__main__":
    prepare()
