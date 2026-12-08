"""pytest plugin used ONLY by test_search_mutation_proofs.py: search_articles ignores its filters (in memory, no file changes)."""
import fdp_mcp.search as S

S.validate_filters = lambda filters, cat: {}
