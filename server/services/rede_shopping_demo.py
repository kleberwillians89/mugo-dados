"""Reserved identifiers for the two synthetic units; no authorization effect."""
CLIENT_IDS = frozenset({"demo-rede-shopping-1", "demo-rede-shopping-2"})

def is_demo(client_id: object) -> bool:
    return isinstance(client_id, str) and client_id in CLIENT_IDS
