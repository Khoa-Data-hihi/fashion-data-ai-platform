"""pytest plugin used ONLY by test_mutation_proofs.py (`-p mutation_profile_lines`): makes get_customer_profile report one
line too many (COUNT(*) + 1) in memory. It changes no file; the customer-profile goldens that check lines must then fail.
Never loaded in a normal run."""
import fdp_mcp.customers as C


def _off_by_one(customer_id):
    return (f"SELECT SUM(price), COUNT(*) + 1 FROM {C.FACT_LINE} WHERE customer_id = ?", [customer_id])


C.build_totals_query = _off_by_one
