from features.db.db import fetch_one
from features.players.player import Player

def create_player(name, position, number, birth_year) -> Player:
    query = """
        INSERT INTO Players (name, position, number, birth_year)
        VALUES (?, ?, ?, ?)
        RETURNING id, name, position, number, birth_year
    """
    params = (name, position, number, birth_year)
    result = fetch_one(query, params)
    return Player(*result)
