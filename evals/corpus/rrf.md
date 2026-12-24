# Reciprocal Rank Fusion
Reciprocal Rank Fusion (RRF) merges several ranked lists without comparing their raw scores. Each item gets the sum of 1 / (60 + rank) over the lists it appears in. Items found by both keyword and vector search rise to the top. The constant 60 comes from the original paper by Cormack and colleagues.
