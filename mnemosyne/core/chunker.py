def chunk(text: str):
    # simple chunker placeholder
    return [text[i:i+500] for i in range(0, len(text), 500)]
