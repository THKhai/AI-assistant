# RAG basics
Retrieval-augmented generation (RAG) answers a question in two steps: first retrieve the most relevant passages from a document store, then let the language model write an answer using only those passages. Chunk size matters: chunks that are too large dilute relevance, chunks that are too small lose context. A common default is 512 tokens with an overlap of 64 tokens.
