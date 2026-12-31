"""Explicit preparation step for a fresh installation. No API credentials needed."""

from pathlib import Path

from app.rag.semantic import FILES, MODEL, REVISION, Encoder, model_path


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
    from app.rag import rerank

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

    probe = Encoder(directory).encode(["What are the teaching hours?"])
    if probe.shape != (1, 384):
        raise RuntimeError("Unexpected MiniLM embedding shape.")
    print("MiniLM encoder and offline reranker ready.")


if __name__ == "__main__":
    prepare()
